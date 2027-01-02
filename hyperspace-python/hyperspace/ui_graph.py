"""The GRAPH page: both graphs on one canvas; the
modulation edited on it.

`page(panel, dt)` draws the deck's graph, read as values through the panel's client (`view_of`, `Surface.graph`; the model is `graphmodel`'s), on one `imgui_node_editor`
canvas: the controllers, the analyzer, the LFOs, the modifiers and the
macros on the left, the params grouped under the render node that owns
them, the render graph's own image / geometry / mask cables, the
outputs last. Cables are coloured by what they carry (`COLOURS`); a value
cable's thickness follows its reading; a dormant one is faint.

**Legible by default**:
every node starts **collapsed** — its title and at most five short lines
(`graphmodel.summary`: what it holds, how much is patched, its live
reading), no row per port, one ``in`` and one ``out`` stub on its title
line. Every value / trigger cable between two collapsed nodes is **one
wire** (`graphmodel.VBundle`, drawn from stub to stub, as thick as it is
many, capped; hover lists its cables; selected, the side pane lists its
rows, each route as its row (`_row`); Delete is refused in words). An
expanded node's cables leave its own ports and meet at a collapsed
neighbour's stub, so its patched ports show. A render cable stays one wire each,
drawn to a collapsed node's stub. A node's **+** (or the head's **expand
all**) expands it: its ports, a folded section a port group
(`graphmodel.sections`: its header and its patched ports, until it is
unfolded), and, both ends expanded, the real cables. A pin is lit while
a wire drawn this frame ends on it (`lit_pins`). A drag onto a collapsed
node's stub opens a picker of its ports (`open_land`, `land`) and lands
through `Edit.connect`; right-click a node for Learn on any of its params.
The collapse state is the page's UI state (`st["open"]`), saved nowhere.
**Turbo Tidy** (the head's chip, flames off it while hovered, or T) forgets every
position, lays the nodes out again as they are (an expanded node stays expanded) and says what it did, leaving the canvas where you left it; the details chip shows only with a selection on a narrow page.

An expanded node folds its port groups (the hands' axes, the desk's
knobs) one by one. (`is_open` and `drawn_cable` serve any cable inside a
subgraph.) A desk
layer that is down (SHIFT not latched, or latched) draws its node and its
ports faint. Hovering a cable says its reading and its depth; a
port, its reading; a device, its status. Selecting a route shows its
route row (`ui_routing._row`, the same widgets, the same table) beside
the canvas — below it while the page is narrow — selecting an effect's
node shows its strip (`ui_fx.strip`), and a modifier's node the
MODIFIERS strip's editor for it (`ui_routing.modifier_block`:
GRAPH edits the routes and the modifiers).
Any other node shows its params as the panel's own rows:
`_param_rows`, `Panel._row` per param port — patched first in
each group, an alias left out — so an edit is the param's (undo, dirt,
modulation as on every page); past `FOLD_AT` rows each group folds, a
group holding a patched port open at first. A node with a page has an
**open on <PAGE>** chip at the top (`home_page`, `open_on`: a media
channel's MEDIA with it selected, an envelope's SEQ …); a
switch has none — its side panel is its control: a chip per input named
by what feeds it, the pick lit, a click its pick (`_switch_block`) — and
nor has an LFO: its view is its whole editor, the where line and the
scope (`ui_lfo.view`) above its knobs. Nor has the shape: its side panel
is its whole state, the wireframe preview (`_wireframe`) over its sections
(`ui_shape.draw`: shape, transform, spin, look, the fractal's while it is
one). Nor has the faces pattern: its side panel is its whole state
(`ui_pattern.draw`: the pattern and its swatches, the eight inputs, the media);
a camera's (`ui_camera.draw`: its field of view, its orbit and where it stands);
an instancing node's (`ui_instances.draw`: its copies, what they are of).
A **page node** has no side panel: the meta controller's things whose
controls are all on a section (`page_node`: the Leap, the analyzer, an
output window and All outputs, the master, band, output and hands
groups) show that section when clicked, and the selection's view, while
one is selected, is that section (`ui_pane.show`).

**Editing the modulation**: a cable dragged between two pins
(`_create`) or deleted (`_delete`) is a cable verb sent to the engine
(`cable_send`: ``connect``, ``disconnect``), landed through the edit layer
and the table's own calls — the same table a row edits, so either
shows the other's change next frame — as one undo step of its own. A taken
param asks Replace / Keep, the engine's question drawn by the Replace / Keep modal;
a refusal says why on the status line (`st["note"]`) and on the drag, asked
``dry`` while it is held.

**Every right-click menu on the canvas is described, not drawn**
(`ui_menu.Menu`, built in `_popup`): the rows and the action behind each
are the same whichever renderer draws them, and the renderer is dkit's
measured ContextMenu panel where the kit is there, imgui's own menu items
with ``HYPERSPACE_KIT=0``. A menu opened over the canvas is a popup window
of its own, so `replay.keep` leaves it out of the `panel:graph` texture —
it is on the screen, never in the picture.

Right-click: a param's `mod`
pin offers the param menu's Learn items (`Panel._ctx_learn_block`, the same
function), a cable offers "insert" (a modifier onto it) and delete, the
canvas the node picker (a modifier of each kind, a macro, and an LFO or an envelope, up to its bank's cap: `add_voice`), a modifier,
macro, LFO or extra envelope node delete (an LFO or envelope through its
bank, one undo step; a lane envelope 1–5 refused). A sequencer lane's
envelope binding is a ``lane`` cable: it is never deleted, only rebound
(a lane's pin dragged onto an envelope's ``fire`` base stub). A free modifier node dropped onto a lit cable is
inserted into it (`dropped`). **The seam with the render edits**: `_create` and
`_delete` dispatch by the pins' type through `CREATE` / `DELETE`; value and
trigger cables are this file's handlers, image / geometry / mask are the render edits'.

**Edits** (the render graph): a cable dragged between two
image ports is a wire in the loadable patch's graph (`graphview.Edit.wire`),
type-checked while it is dragged — a port of another type, a port that
does not exist, a loop: the cable goes red and the tooltip says the
words a loadable patch file would get; a geometry cable from a hands node into
the scene or the layer is where that node is drawn. Right-click the
canvas for the picker (an effect instance, a hands node, a composite);
right-click a render node to delete it or set a composite's blend;
Delete — or ⌫, a Mac's delete key — takes a selected render cable or
node out of the graph, with the canvas focused (`_delete_key`). A box
dragged on the background selects the nodes in it; with ⌥ (Option) held,
the cables it touches instead (the widget's own link select: nodes and
cables are never selected together), so Delete takes many cables at once. Each
edit is one undo step and dirties the loadable patch; the renderer builds the
graph again from it. Each is a command (`wire`, `disconnect`, `drop`),
its undo step the engine's, pushed only once the edit lands.

**The free graph**: the pattern, the switches
and the shape's `faces` port are drawn like the other render nodes
(`graphview.build`). The picker adds a node on no wire, where the menu
opened (`add_render`): faint, "reaches nothing", until it is wired in. A
render cable's menu offers "insert ▸" (`insert_node`: effects ▸ and
every other picture node kind, `graphmodel.INSERT_MENU`); **any picture
node let go on a picture cable is spliced into it** (`dropped`,
`Edit.place_node`, `graphview.INSERT_PORTS`): the cable's picture into
its inlet, its picture on into whichever port the cable fed. A node with
several inlets (a composite's under and over, a switch's in1 … in8) asks
which on release (`st["onto"]` with `inlets`, `put_onto`); a source (a
channel) takes the cable over: it feeds the port instead, and what did
keeps its other consumers. **The drag shows
what the drop will do** (`onto_plan`, `_drag_preview`): the
cable it will go onto — of those through the node's box, the one nearest
its centre — is drawn thick in the drop colour, and every other cable
that could take the node dims (a spotlight: a picture cable is already
red, a trigger already orange); a cable that could never take it (a
value cable under a picture node, a bus cable, a mask or depth cable:
the plan's `cold`) keeps its colour,
so "won't take it" reads differently from "not near enough", and near
one the reason is beside the pointer, which otherwise says what letting
go does; nothing lit, nothing happens. The release acts on the plan the
last drag frame lit (`st["press_plan"]`), never on a plan re-asked at the
editor's grid-snapped position. Two cables as near: a chooser names each
("Look-back → Acid") and the pick takes it (`st["onto"]`, `put_onto`). A
node already wired only moves on the canvas — unless ⌘ is held: then
it lights a cable as a free one does, and let go on it moves there (out
of its place, its chain closed over it: reordering the run; a source's
old consumers lose their feed, and the line says so). Without ⌘
the pointer says to hold it from the drag's start. A node that never
splices (a geometry, a hands guide, a matte, a window) is refused in
words over a picture cable, as a modifier is. A free modifier goes
onto a route or a modifier's input the same way; several nodes dragged
together only move. A member dropped out of its open group onto a cable
leaves the group and is spliced, two steps. A group node dropped on a
cable only moves (later). A compile error colours an effect
node's title and is its hover (`effect_errors`). The selected node is
published on the
panel (`publish`: `Panel.graph_selected`, the one selected
node's id, and `graph_selected_at`) for whoever is not this view — a
controller's node mode, the side pane — as of the
last frame this page drew; a loadable patch landing without that node lets it go
on any page (`settle`); `select_id` / `Panel.select_graph_node` select
one from outside, and `node_params` / `Panel.graph_selected_params` are
its registry ids.

**The wired frame**: the canvas is the loadable patch's wired frame,
in the owner's ids and words — every node of it titled for what it is
(`graphview.label_of`: "Look-back", "Hands guide 1", "Channel A", a window
by its config name), its hover what it does with its id and its params'
prefix (`graphview.hover_of`), the side panel's header the same
(`graphview.side_head`). Every node and wire of it deletes; only a type
error and a loop refuse, and a window keeps itself (its wires go). The
picker is grouped by primitive — starters ▸ (the scene chain
`shape → scene → All outputs`, tracers, tracers + dream, dream on a
picture, feedback (a delay loop with a blend, the
trails mechanism from here — many allowed), cut-out, each a
pre-wired group in one gesture, laid left to right where the menu opened;
a picture cable's menu has the tracers, dream and feedback ones, on its
picture, and a picture node's menu has **add feedback after**, the loop on
the cable out of it, laid under the node's box: `render_node_menu`,
`add_feedback_after`, `node_below`), scene ▸, look-back ▸, pictures ▸, effects ▸,
slot on ▸ (one more picture through an effect, on its own node) —
a frame node the section has drawn disabled
(`render_picker`).

A node can be moved: where it is dropped is saved, in the
loadable patch's ``layout`` for the look's nodes (the loadable patch is then dirty)
and the meta controller's ``layout`` for its own (`graphview.home`), which saves itself. An unplaced
node takes its place by its cables (`ui_graph_layout.layout`), left to
right, over a ground of dots — one at each crossing of the
editor's grid, its ruled lines pushed transparent, each grid below the one
in view fading in as the canvas is zoomed towards it (`_dots`). A node with
nothing in and nothing out — an unused macro, an unpatched LFO, a group no
cable reaches, a lost device — is
not drawn (`drawn_node`) until it is patched or the picker brings it on
(`reveal_node`: macro ▸, media ▸, LFO ▸ and envelope ▸ above "new", the
sequencer, the ground, and **external ▸** for what is outside the patch);
Delete on one brought on that way takes it off again (`take_off`).
**Tidy** (`tidy`) forgets every position on the
canvas and lays the nodes all
out again, each at the size it has (an expanded node stays expanded), left to right by the flow layout (`ui_graph_layout.flow`:
each node one column past what feeds it, a passing
cable given a lane in each column it crosses, the order down a column
picked for the fewest crossings) — one undo step for the positions (`forget`) —
and says so on the status line ("laid out 36 nodes ·
12 idle off the canvas", or "already
tidy"). **T** does it too (`KEY`, `tidy_pressed`: no row in
`routing.keymap`, the key left the overlay for it, and a
row the owner learns onto T takes it back). **C** collapses every node and
**⇧C** expands every node (`ALL_KEY`, `_all_key`: what the canvas menu's
chip does, said on the status line). The tidy does not move the
canvas: the zoom and the place you are looking at stay as they are. **`**
is what frames every node in what the pane leaves of the canvas (`FIT_KEY`,
`ask_fit`, as the canvas's open and every load do). **A** opens the add
menu where the pointer is (`ADD_KEY`, `add_pressed`), the same picker the
background's right-click offers, searchable from the first keystroke.
**X** runs the crossfade (`FADE_KEY`, `_fade_key`: the command the head's
fade chip sends).
**The side pane** (`ui_pane.py`) shows one
view at a time at its full height: the selection's details
(`_side`; with nothing selected, an empty view), or the body of one
of the other pages, which this page's pane is the only home of (no rail; this page is always drawn, and `Panel.page` is the view).
A left click on the canvas that leaves something selected brings the
selection view up (`_note_pick`). It lies under the canvas on the panel's narrow
page; the **details beside / below** chip moves it (a page 720 px wide
puts it in a side column by itself, no chip). **The side column is resizable**: a grip on its left edge drags it between `SIDE_MIN` and what
leaves `CANVAS_MIN` of canvas (`side_width`), and the width is this Mac's,
kept in the panel's settings (`ui_pane.read_doc`: `read_side` / `write_side`, written when
the drag lets go), so it holds across loadable patches, shows and relaunches.
**The pane shuts**: the button at the right end of the page's top bar
(`_top_bar`) and ] (`ui_nav`'s ``ui.side``, `Panel.side_open`) shut it and
open it. Shut, the canvas has the page to its edge; no body draws, and a
view shown meanwhile is the one up when it opens. Open or shut is this Mac's too (`read_open` /
`write_open`, ``graph.side_open``), written when it changes.

**The editor context** is the widget's own C++ object: made on the first
draw of the page, held in the panel's state (``panel._graph``) — not in
this module — so a hot reload of this file keeps drawing on the same
context and makes no second one; destroyed by `close` (`Panel.close`,
which app.py calls on quit and on ⌘R before imgui shuts down). Its
settings file is off (`Config.settings_file = ""`): the positions are
the loadable patch's and the meta controller's, never a NodeEditor.json beside the app.

**The start zoom** is that settings file's one use: the binding
has no zoom setter, and only the editor's first load reads a zoom. `_canvas`
makes a temporary file holding just a view (`start_view`) for the editor it
creates, and `_start_view_read` turns the file off again right after the first
`ed.begin`, before that frame can save anything. So a zoom is set once per
editor, and `graphmodel.SCALE` and every saved position stay as they were.
Nothing else sets one, and a canvas's change of size keeps both the zoom
(`CanvasSizeMode.center_only`) and the corner (`keep_corner`).
"""

from __future__ import annotations

import colorsys
import contextlib
import dataclasses
import itertools
import json
import math
import os
import random
import tempfile
import time
from collections.abc import Callable
from contextlib import contextmanager, suppress
from types import SimpleNamespace

from imgui_bundle import imgui
from imgui_bundle import imgui_node_editor as ed

from . import (
    graphmodel,
    multitouch,
    pinch,
    ui,
    ui_analyzers,
    ui_block,
    ui_browse,
    ui_camera,
    ui_client,
    ui_decks,
    ui_fields,
    ui_fx,
    ui_graph_layout,
    ui_instances,
    ui_interface,
    ui_kinect,
    ui_kinect2,
    ui_kit,
    ui_lfo,
    ui_loadable,
    ui_macro,
    ui_media,
    ui_menu,
    ui_nav,
    ui_pad,
    ui_pane,
    ui_pattern,
    ui_players,
    ui_playlist,
    ui_record,
    ui_ribbon,
    ui_routing,
    ui_shape,
    ui_shape_map,
    ui_tempo,
)
from . import ui_effect_picker as fxpick
from . import ui_patch_picker as patchpick
from .groupwords import group_title
from .hands import panel as ui_hands
from .libraryspec import PATCHES
from .nodespec import (
    CAMERA_KIND,
    CANVAS,
    CANVAS_ALPHA,
    CANVAS_ALPHA_ID,
    CANVAS_FIT_ID,
    CANVAS_FITS,
    CANVAS_ON,
    INSTANCES_KIND,
    NODE_MODE_NO_PARAMS,
)
from .nodespec import RED as RED_RGB
from .paramspec import KEY_GROUP, Kind
from .routespec import MODIFIER_KINDS
from .surface import Batch, Command
from .surface.refusal import NO_NODE

STATE = "_graph"         # the panel's attribute: survives a reload of this module
COLOURS = {
    graphmodel.VALUE: imgui.ImVec4(0.86, 0.86, 0.88, 1.0),
    graphmodel.TRIGGER: imgui.ImVec4(1.0, 0.74, 0.28, 1.0),
    graphmodel.IMAGE: imgui.ImVec4(*RED_RGB, 1.0),     # ui.RED: the one red
    graphmodel.GEOMETRY: imgui.ImVec4(0.38, 0.72, 1.0, 1.0),
    graphmodel.MASK: imgui.ImVec4(0.72, 0.52, 1.0, 1.0),
    # a field cable, green — no other cable is, and it reads as
    # "a map", not a picture
    graphmodel.FIELD: imgui.ImVec4(0.36, 0.86, 0.56, 1.0),
    # a camera cable, amber: what a scene is seen through
    graphmodel.CAMERA: imgui.ImVec4(0.95, 0.80, 0.30, 1.0),
}
# a cable of a kind with a colour of its own, whatever it carries (not white,
# as the value cables nearly are)
KIND_COLOURS = {graphmodel.NODE_MODE: imgui.ImVec4(*graphmodel.NODE_MODE_RGB, 1.0)}
DORMANT_ALPHA = 0.22
THIN, THICK = 1.5, 5.5   # a value cable at rest and at full reading
WIRE = 3.0               # a render cable, a trigger
NODE_W = 190.0 * graphmodel.SCALE    # a node's inner width
DENSITY_STEP = 0.1                  # `canvas_density`: 1.3 lands exactly
DENSITY_MAX = 4.0
DENSITY_SETTLE_S = 0.3              # `held_density`
PIN = 12.0               # a pin's square: a bigger target for a trackpad
# a pin's hit target is never under MIN_PX screen px, however far out
# the canvas is zoomed — the drawn pin stays PIN; the hit rect grows
# (`pin_hit_size`), held to its row and to the pins beside it
MIN_PX = 22.0            # a pin's hit target, at least, in screen px at any zoom
STUB_REACH = (graphmodel.COL_W - NODE_W) / 2 + PIN   # a stub's hit, outward past the node's edge:
#                          at most half the gap between two columns, so two columns' stubs never meet
GROW_LEFT, CENTRED, GROW_RIGHT = -1, 0, 1   # where a pin's hit rect grows from its drawn square
SIDE_W = 320.0           # the side column's width at first, when the page is wide enough for it
SIDE_MIN = 240.0         # …the narrowest a drag may make it
FIT_WAIT = 1             # frames a fit waits: a new loadable patch's nodes are measured on its second
FIT_TRIES = 30           # …and frames it goes on asking while none is measured yet
FIT_TOGETHER = 3         # frames apart a load's new name and new graph may land
FIT_A, FIT_B = "n:@fit.a", "n:@fit.b"   # the fit's two invisible corners (`_fit_when_asked`)
CANVAS_MIN = 240.0       # …and the canvas it must leave beside it
GRIP_W = 8.0             # the drag grip on the column's left edge
TOGGLE = 24.0            # px: the rail's and the pane's shut / open buttons on the top bar, squares
TOGGLE_ID = "graph.side.toggle"
TOGGLE_ICON = "panel_right"         # Lucide's (hyperspace/dkit/icons.py)
TOGGLE_TIP = ("Shut the side pane: the canvas has the whole page (])",
              "Open the side pane (])")            # while open, while shut
WIDE = 720.0             # …which is this wide; narrower, the selection goes below
TEMPO_GAP = 12.0         # px between two of the head's cards, and between the head and the side pane
PATCH_W = 232.0          # the patch's block on the head (`_patch_block`)
CANVAS_W = 232.0         # …and the canvas's (`_canvas_block`)
PATCH_NAME_Y = 20.0      # px from a block's top to the row under its title
NO_PATCH = "no patch loaded"
KINECT_PANES = {"kinect": ui_kinect, "kinect2": ui_kinect2}     # by device kind
RAIL_PAD = 8.0           # px between the rail's edge and its cards
RAIL_LIFT = 2.0          # px the rail's child starts over its first card (`_rail`)
RAIL_ID = "graph.rail.toggle"       # the rail's shut / open button
RAIL_ICON = "panel_left"            # Lucide's (hyperspace/dkit/icons.py)
TOP_H = 36.0             # the page's top bar (`_top_bar`): the two toggles, the patch's name and the status line
TOP_NAME_SIZE = 14.0     # px: the name's face on it
NAME_SHARE = 0.4         # of the bar between the buttons, the most the name takes
RAIL_TIP = ("Shut the controls: each card is a bar that opens it ([)",
            "Open the controls: every card whole ([)")
BAR_W = 28.0             # a card drawn as a bar (`_bar`), where there is no room for it whole
BAR_ICON = 14.0          # …its icon
RAIL_BAR_H = 56.0        # a bar's length down the shut rail
BAR_MARK = 4.0           # …and the mark down its length
BAR_EDGE = 8.0           # px a bar's popup keeps from the window's edge
BAR_TIP = "click: the whole card"
# the cards give way to bars in this order as their room shrinks: what is
# played by hand stays whole longest
COLLAPSE = ("canvas", "patch", "record", "tempo", "decks")
CARD_PAD = 8.0           # px between a head block's card and the block on it
CARD_ROUND = 10.0        # a card's corners: squarer than the pads on it
CARD_FILL = imgui.ImVec4(0.058, 0.058, 0.066, 1.0)   # a card's ground: between the page's and a pad's
BELOW_H = 240.0          # the selection's height below the canvas
TIMES = 120              # draws the SYSTEM line's median is over
KEY = "T"                # tidies: no row in `routing.keymap` (a test holds it so)
FIT_KEY = "GRAVE_ACCENT"  # ` …and fits: every node in view, as a load does. No row either
ADD_KEY = "A"            # …and opens the add menu where the pointer is. No row either
ALL_KEY = "C"            # …and collapses every node; with SHIFT, expands every node. No row either
FADE_KEY = "X"           # …and runs the crossfade, as the head's fade chip does. No row either
TIDY_CHIP = "Turbo Tidy##graph"     # the flow layout's tidy chip
TIDY_TIP = ("Forget every position on the canvas and lay the nodes all out again, expanded "
            "ones still expanded, left to right, the way the signal flows: each node one column past "
            "what feeds it, each cable given room past the columns it crosses "
            "(T does it too; ⌘Z puts the positions back)")
COPY_NOTHING = "nothing to copy: select an effect, then ⌘C"
PASTE_NOTHING = "nothing copied yet: select an effect and press ⌘C"
COPIED = "{of} copied: ⌘V adds a slot to it — one more picture through it, with its knobs"
# the canvas's ground: a dot at each grid crossing instead of the editor's
# ruled lines, which read as a grid of boxes behind the boxes that matter
DOT_R = 0.98             # px on screen a dot's half-width, whatever the zoom
#                          (a square's corners: a touch under the circle it replaced)
DOT_ALPHA = 0.16         # of `ui.TEXT`: a dot covers far less ground than a ruled line,
#                          so it carries more ink than one and still reads quieter
DOT_MIN_PX = 16.0        # the closest two dots come on screen at full strength;
#                          the grid below sits at half that and fades in over the step
DOT_FLOOR = 0.08         # of `DOT_ALPHA`: fainter than this, a dot is not drawn at all
DOT_MAX = 24000          # dots in one frame, at most
BESIDE_TIP = ("Where the selection's details go: beside the canvas or under it — widen "
              "the window to give both room (in a window this wide they sit beside by themselves)")
FAINT_TIP = (f"{graphmodel.REACHES_NOTHING}: no path from it ends at an output, the faces, "
             "the pattern or the run — it never runs. Wire it in, or drop "
             "it on a picture cable")
UNFED_TIP = (f"{graphmodel.FED_BY_NOTHING_LINE}: nothing is wired into its input, so it is "
             "never built and draws nothing — wire {need} into it on the canvas")
# a bundle's thickness follows how many cables it holds, capped
BUNDLE_STEP = 0.5        # px a cable, past the first
BUNDLE_MAX = 7.5         # the cap: a bundle of ten cables or more (3 + 9 × 0.5)
EXPAND_TIP = "Expand this node: a row per port, its real cables"
COLLAPSE_TIP = "Collapse this node: its title and a few lines, one wire per neighbour"
SHOW_ANALYZERS_TIP = ("Show the analyzers listening to this interface, a node each "
                      "(a lane with no cable yet is wired from its analyzer's node)")
FOLD_ANALYZERS_TIP = "Fold the analyzers into this node: their cables leave it, one outlet a lane"
ALL_TIP = ("Expand every node (a row per port, every cable) — or collapse them all back "
           "to a handful of boxes and wires (C collapses them all, ⇧C expands them all)")
COLLAPSED_ALL = "every node collapsed"
EXPANDED_ALL = "every node expanded"
# the **preset only** chip starts lit, for every loadable patch
# (a constant so the tests' autouse fixture can start them on the full canvas)
PATCH_ONLY = True
PATCH_ONLY_TIP = ("Lit: only the patch's own nodes, what is wired to them and the windows "
                   "they reach. Controllers, modulation and macros are left off the canvas "
                   "(nothing is changed, only not drawn). Click to show everything.")
# the Canvas node's picture behind the nodes — output 1's until a picture is
# wired into it — fixed to the page (it neither pans nor zooms), in the
# canvas the side pane leaves as its fit says (`backdrop_placed`), the editor's
# own ground laid over it at 1 − its alpha (`outputs.CanvasState`, the
# `output.canvas.*` params', rows of the Canvas node and nowhere else)
# the trackpad: two
# fingers moving pan the canvas — the editor itself only zooms on a wheel
# — and ⌘ with them zooms. GLFW gives a trackpad's scroll as a tenth of
# its pixels, so 10 px a unit follows the fingers; a mouse's notch is one unit
PAN_PX = 10.0
# while the panel is on the deck off air, what is on air in the canvas's
# top-right corner, this share of the canvas's width, framed red
MONITOR_W = 0.22
MONITOR_TIP = "What is on air: output 1, as the room sees it. Behind the nodes is the deck off air."
OFF_AIR_FRAME = 3.0     # the red canvas frame's thickness, in points, while the panel is off air
# a picture node's body is the picture it makes — its
# thumbnail (`outputs.PreviewTextures`) in a box at the node's width
# (`ui_graph_layout.THUMB_H` tall), fitted whole; a geometry's scene picture is
# drawn at `FAINT_PIC` of its brightness (`graphmodel.THUMB_FAINT`)
FAINT_PIC = 0.4
THUMB_GROUND = (0.0, 0.0, 0.0, 1.0)    # the box before (or without) a picture
# the shape node's side panel: the polytope alone, as white lines on black
# (`_wireframe`, drawn by the renderer: `Renderer.want_wire`) — the shape as
# it turns now, without the scene's faces, points, pattern or effects; a
# square this wide (capped) at the top
WIRE_MAX = 260.0         # px: the square's side at most
WIRE_TIP = ("The shape alone, live: its edges at the angles it is drawn at — no faces, "
            "points, pattern or effects")
# the canvas menu's **pictures · tint cables** switch, off by
# default (plain red), page state only — never the loadable patch's or the meta controller's.
# Lit, a picture cable's red leans by its maker's dominant hue
# (`PreviewTextures.hue`), at most `TINT_SPAN` turns either side of red
# (`tint`): red stays the colour of a picture cable, its lean says what
# flows; a picture with hue strength `TINT_FULL` or more leans all the way,
# a grey one not at all
TINT_LABEL = "pictures · tint cables##graph"
TINT_TIP = ("Lit: each picture cable's red leans by the colour of the picture it "
            "carries — toward orange for yellow-green pictures, toward rose for "
            "blue-violet ones; red, cyan and grey pictures leave it red — read from its "
            "maker's thumbnail once a second. Off: plain red. A view setting: not saved "
            "with the patch or the meta controller")
# the head's menu. `canvas_words` reads the
# toggles' words off this table, in the menu's order
CANVAS_POPUP = "##graph.canvas_menu"
CANVAS_TIP = ("What the canvas draws: expand all, patch only, "
              "tint cables, gpu cost. Its words are what is on")
CANVAS_TOGGLES = (("patch_only", "patch only"), ("tint", "tint"), ("cost", "gpu cost"))
TINT_SPAN = 20.0 / 360.0
TINT_FULL = 0.25
# the canvas menu's **gpu cost** chip, off by default, page state only (never
# the loadable patch's or the meta controller's). Lit, every render node is marked by its
# GPU time per frame: its border and ground lean from black toward a hot white by
# its share of the costliest node's time (`heat_rgb`), a badge above it says its
# time ("#1 · 2.10 ms" for the three costliest), and a node that made nothing
# this frame says so instead of reading as free; the head says the frame's total
# and its three costliest. The times are the SYSTEM page's rolling medians
# (`render.PassTimer`), eased over `COST_TAU` seconds so the marks hold still
# (`ease_costs`, `rank_costs`). Off, the renderer is not asked (`gpu_watch`) and
# nothing is drawn: it costs nothing
COST_LABEL = "gpu cost##graph"
COST_TIP = ("Lit: every render node marked by its GPU time per frame — the costliest "
            "glows white, the cheap ones stay dark; its time on a badge above it, and "
            "the frame's total with the three costliest on the line under the head. "
            "A node that made nothing this frame says so. Eased over about a second. "
            "A view setting: not saved")
COST_TAU = 1.0              # seconds: how slowly a node's mark follows its time
COST_TOP = 3                # the costliest nodes the head names
COST_FILL = 0.55            # how far a node's ground goes up the ramp at the costliest
COST_BORDER = (1.5, 4.0)    # its border's width, cheapest to costliest (canvas units)
COST_BADGE_H = 22.0         # the badge's height above the node (canvas units)
COST_NOTHING = "made nothing"
COST_FAINT = imgui.ImVec4(0.55, 0.55, 0.58, 0.9)     # "made nothing": a grey badge
COST_INK_DARK = imgui.ImVec4(0.05, 0.05, 0.05, 1.0)  # a badge's words on a light ground
COST_INK_LIGHT = imgui.ImVec4(0.95, 0.95, 0.95, 1.0)  # … and on a dark one


# ---------------------------------------------------------------- state and context

def _state(panel) -> dict:
    """The page's state on the panel. Every key by `setdefault`, so a key
    missing from a dict an older build of this file made is added, across a
    hot reload."""
    st = panel.__dict__.setdefault(STATE, {})
    for k, v in (("editor", None), ("ids", {}), ("names", {}), ("applied", {}),
                 ("unfolded", set()), ("view", None),
                 ("key", None), ("tidy", False), ("times", []), ("created", 0),
                 ("beside", False)):
        if k not in st:
            st[k] = v
    for k, make in EDIT_STATE:                     # the edit keys
        st.setdefault(k, make())
    st.setdefault("said", "")               # the last render edit
    # the expanded nodes (every other one is collapsed: the
    # default), the bundles drawn last frame by id, how many wires were
    # drawn, a drag let go on a collapsed node's stub (its port picker), a
    # drag let go in empty canvas (its add menu) and the wiring that menu's
    # pick waits for (`_sprout_settle`)
    for k, make in (("open", set), ("bundles", dict), ("wires", int), ("land", lambda: None),
                    ("onto", lambda: None), ("sprout", lambda: None),
                    ("sprout_wire", lambda: None)):
        st.setdefault(k, make())
    st.setdefault("pan", (0.0, 0.0))        # canvas units every position is moved by
    st.setdefault("patch_only", PATCH_ONLY)     # on for every loadable patch, kept across loads
    st.setdefault("hide", frozenset())      # the node ids that view leaves off this frame
    # the nodes the picker added this session (canvas ids), drawn
    # whatever the chip says, and though idle, until deleted (`reveal_node`):
    # never saved, not an undo step
    st.setdefault("revealed", set())
    st.setdefault("tint", False)            # plain red until lit
    st.setdefault("wire_style", WIRE_STYLES[0])     # how a cable is drawn (`WIRE_STYLES`)
    st.setdefault("wire_dim", False)        # lit: cables off the selected or hovered nodes fade
    st.setdefault("wire_faint", frozenset())        # … the wire ids faded this frame
    st.setdefault("cost", False)            # no gpu cost marks until lit
    st.setdefault("cost_ms", {})            # … each node's eased time, while lit
    st.setdefault("thumb_hover", None)      # the node whose thumbnail the pointer is on
    # the effects whose thumbnail shows the test card through them, not their
    # picture (`card_shown`, the "card" chip on the thumbnail), by their
    # thumbnail's name: a view setting, never saved, not an undo step
    st.setdefault("card", set())
    st.setdefault("tints", {})              # cable id → its tinted colour, this frame
    # the side column's width (None until this Mac's file has been
    # asked), whether its grip is held, and the machine folder the width is kept in
    st.setdefault("side_w", None)
    st.setdefault("side_drag", False)
    # the pane's and the rail's open state as this Mac's settings have them
    st.setdefault("side_open_kept", None)
    st.setdefault("rail_open_kept", None)
    st.setdefault("machine", None)
    # the side pane's save-as-patch form (``[group id, name, note]``), the browser's listing
    st.setdefault("onto_lit", None)         # a dragged node's `onto_plan`
    st.setdefault("press", None)            # … and the node the mouse went down on
    st.setdefault("press_plan", None)       # the last plan the drag lit (the drop's)
    st.setdefault("onto_cold", None)        # … and the cables that could never take it, cached
    st.setdefault("carry", None)            # the nodes in hand (`pick_up`), until a click
    st.setdefault("patch_form", None)
    st.setdefault("patch_list", None)
    return st


# the last refusal's words (shown on the status line until the next
# edit), each drawn pin's canvas position (a drop onto a cable is found by
# it), the right-click menu's subject, the canvas point the picker opened at
EDIT_STATE = (("note", str), ("pin_xy", dict), ("menu", lambda: None), ("menu_at", tuple))


def start_view(zoom: float) -> str:
    """A temporary settings file saying only "start at `zoom`" (screen points
    per canvas unit), for `Config.settings_file`. "" for 1:1 or if no file can
    be written: the editor's own start, since no zoom is worth a launch."""
    if zoom == 1.0:
        return ""
    view = {"scroll": {"x": 0, "y": 0}, "zoom": zoom,   # (an empty rect: the zoom is taken as given)
            "visible_rect": {"min": {"x": 0, "y": 0}, "max": {"x": 0, "y": 0}}}
    try:
        fd, path = tempfile.mkstemp(prefix="hyperspace-graph-view-", suffix=".json")
    except OSError:
        return ""
    try:
        f = os.fdopen(fd, "w")
    except OSError:
        os.close(fd)
        with suppress(OSError):
            os.unlink(path)
        return ""
    try:
        with f:
            json.dump({"nodes": {}, "selection": None, "view": view}, f)
    except OSError:
        with suppress(OSError):
            os.unlink(path)
        return ""
    return path


def _start_view_read(ctx, path: str) -> None:
    """After the first `ed.begin`, which read the start view: the settings file
    off before the editor can save into it, and gone."""
    ed.get_config(ctx).settings_file = ""
    with suppress(OSError):
        os.unlink(path)


def canvas_density(base: float, units: float) -> float:
    """The density to bake the canvas's glyphs at, with `units` canvas units a
    point: the editor scales vertices, so a word zoomed 1.3× at 1x is a 20 px
    glyph stretched to 26, and soft. Baked at the size it lands, it's sharp. Up in
    `DENSITY_STEP`s, so a zoom's sweep bakes a few sizes, not one a frame; never
    under `base` (zoomed out, as before), never over `DENSITY_MAX`."""
    wanted = base / max(units, 1e-3)
    return max(base, min(math.ceil(wanted / DENSITY_STEP - 1e-3) * DENSITY_STEP, DENSITY_MAX))


def held_density(st: dict, wanted: float, now: float | None = None) -> float:
    """The density to draw at: `wanted` at the start, then only once it has held
    `DENSITY_SETTLE_S`. A new density is a bake and can be a new atlas, up to
    230 ms measured, on the one thread the render shares: a person's zoom makes
    one at its end, soft while it moves, not one a step."""
    now = time.monotonic() if now is None else now
    held = st.get("density_held")
    if held is None or held == wanted:
        st["density_held"], st["density_since"] = wanted, None
        return wanted
    since = st.get("density_since")
    if since is None or since[0] != wanted:
        st["density_since"] = (wanted, now)
    elif now - since[1] >= DENSITY_SETTLE_S:
        st["density_held"], st["density_since"] = wanted, None
        return wanted
    return held


def keep_corner(st: dict, size: tuple[float, float]) -> None:
    """Before `ed.begin`: a canvas that changed size stays at its top-left. The
    editor re-centres on any change of size, moving every node by half of it;
    the pan moves them back in the same frame (`st["pan"]`, as a scroll does)."""
    last, st["canvas_size"] = st.get("canvas_size"), size
    if last is None or last == size:
        return
    k = st.get("zoom", 1.0) / 2.0       # canvas units a point
    px, py = st["pan"]
    st["pan"] = (px + (last[0] - size[0]) * k, py + (last[1] - size[1]) * k)


def editor(panel, settings_file: str = ""):
    """The panel's editor context, made on first use (settings file off, but
    for the start view `_canvas` hands the one it makes)."""
    st = _state(panel)
    if st["editor"] is None:
        cfg = ed.Config()
        cfg.settings_file = settings_file
        cfg.enable_smooth_zoom = True       # a trackpad's small steps zoom a little each
        # a canvas that changes size keeps its zoom. The editor's default rescales
        # with the height: a head's extra line would change a person's zoom.
        cfg.canvas_size_mode = ed.CanvasSizeMode.center_only
        st["editor"] = ed.create_editor(cfg)
        st["created"] += 1
        st["applied"] = {}      # a new context knows no position yet
    return st["editor"]


def close(panel) -> None:
    """Destroy the editor context, if the page ever made one — before
    imgui's own context goes (quit, ⌘R). Safe to call twice."""
    st = panel.__dict__.get(STATE)
    if not st or st.get("editor") is None:
        return
    st.pop("canvas_size", None)
    ctx, st["editor"] = st["editor"], None
    st["applied"] = {}
    ed.destroy_editor(ctx)


def _id(st: dict, name: str) -> int:
    """A stable widget id for a pin, node or cable name (never 0)."""
    ids = st["ids"]
    k = ids.get(name)
    if k is None:
        k = ids[name] = len(ids) + 1
        st["names"][k] = name
    return k


# ---------------------------------------------------------------- the model, per frame

def _maps(panel) -> tuple:
    """(the loaded patch's layout map, the meta controller's) as the client's graph
    read carries them this frame (`View.layouts`, `graphmodel.LayoutMap`) —
    None where there is none, or no client."""
    client = ui_client.of(panel)
    view = client.graph(frozenset(_state(panel)["open"])) if client is not None else None
    return view.layouts if view is not None else (None, None)


def own_layout(panel) -> ui_client.Layout:
    """This panel's own layout (`ui_client.layout_of`)."""
    return ui_client.layout_of(panel)


def _layouts(panel) -> tuple[dict | None, dict | None]:
    """(the loaded patch's layout map, the meta controller's) as this panel has
    them (`ui_client.Layout.placed`), to read — None where the panel has no
    library. A position is written by `_put`."""
    own = own_layout(panel)
    pre, show = _maps(panel)
    return (None if pre is None else own.placed(pre),
            None if show is None else own.placed(show))


def _put(panel, n: graphmodel.VNode, xy) -> None:
    """Node `n` put at `xy` (layout units) on this panel alone: in its own
    layout over the map the node lives in (`_home_map`)."""
    m = _home_map(panel, n)
    if m is not None:
        own_layout(panel).put(m, n.id, xy)


def view_of(panel) -> graphmodel.View | None:
    """The page's view: the deck's graph as its client reads it
    (`PanelClient.graph`: values, rebuilt engine-side when what it is made of
    moves, its readings this frame's), the page's expanded nodes read whole
    and an expanded interface's analyzers drawn. Held as `st["view"]`; None
    with no router."""
    st = _state(panel)
    client = ui_client.of(panel)
    # DEBT: interface-fold-session-only
    st["view"] = client.graph(frozenset(st["open"])) if client is not None else None
    return st["view"]


def is_open(st: dict, nid: str) -> bool:
    """Is node `nid` expanded (every node starts collapsed: its
    title and a few lines, one wire per neighbour)? For a node standing for
    a subgraph, open is also when its rows are drawn as cables."""
    return nid in st.setdefault("open", set())


def collapsed(st: dict, nid: str) -> bool:
    """Is node `nid` collapsed (the default)?"""
    return not is_open(st, nid)


def toggle_open(st: dict, nid: str) -> None:
    """Expand a collapsed node, or collapse an expanded one."""
    st.setdefault("open", set())
    st["open"] ^= {nid}


def expand_all(st: dict, view: graphmodel.View, on: bool) -> None:
    """The head's **expand all** (`on`, in its canvas menu) / **collapse all**."""
    st["open"] = {n.id for n in view.nodes if drawn_node(st, n)} if on else set()


def drawn_node(st: dict, n: graphmodel.VNode) -> bool:
    """Is node `n` drawn? Every node but an idle one
    (`graphmodel.VNode.idle`: nothing in, nothing out), which is drawn only
    once the picker brought it on this session (`reveal_node`): a fresh
    node has no cable yet, and a node that is not drawn cannot be cabled. A folded group's member stays
    folded whatever else says."""
    if n.id in st.get("hide", ()):         # left off by the preset-only view
        return False
    return not n.idle or n.id in st.get("revealed", ())


def hidden_ids(st: dict, view: graphmodel.View) -> frozenset[str]:
    """The node ids the **preset only** chip leaves off the
    canvas (`graphview.patch_only` draws the rest, and so does what the
    picker added this session, `reveal_node`); none while it is off.
    Drawing only: no wire, table or saved position changes, and a node on
    the canvas stays where it is; the layout (`laid_out`) makes no room
    for a hidden node (a tidy lays out what is drawn, with no
    holes), so a node shown again lands where the layout of everything
    would put it, and the next tidy lays it in.
    And a folded group's members, whatever the chip —
    their group's node stands for them until +, and a folded interface's
    analyzers, which its node stands for."""
    fold = frozenset(graphmodel.folded(view)) | frozenset(graphmodel.folded_clusters(view))
    if not st.get("patch_only", PATCH_ONLY):
        return fold
    shown = view.shown if view.shown is not None else frozenset(n.id for n in view.nodes)
    keep = shown | st.get("revealed", set())
    return frozenset(n.id for n in view.nodes if n.id not in keep) | fold


def reveal_node(st: dict, nid: str) -> None:
    """Node `nid` (a canvas id) drawn from now on, idle or not and whatever
    the preset-only chip says (`drawn_node`): a fresh node would otherwise
    land hidden. Page state for this session only:
    never saved, not an undo step, forgotten when the node is deleted
    (`remove_node`). Once the node is cabled into the section, preset only
    draws it on its own."""
    st.setdefault("revealed", set()).add(nid)


def _drawn_id(st: dict, view: graphmodel.View, nid: str) -> bool:
    n = view.node(nid)
    return n is None or drawn_node(st, n)


OFF_CANVAS = "{label}: off the canvas (the picker brings it back)"


def take_off(st: dict, n: graphmodel.VNode) -> str | None:
    """Delete on an idle node the picker brought on: its reveal goes, so it
    is not drawn (nothing of the patch changes: no undo step). Returns the
    words said, or None for any other node."""
    if not n.idle or n.id not in st.get("revealed", ()):
        return None
    st["revealed"].discard(n.id)
    st["note"], st["said"] = "", OFF_CANVAS.format(label=n.label)
    return st["said"]


def drawn_cable(st: dict, c: graphmodel.VCable) -> bool:
    """Is cable `c` drawn this frame as far as subgraphs go: one inside a
    collapsed subgraph node is not."""
    return not c.inside or is_open(st, c.inside)


def hidden_by(st: dict, view: graphmodel.View, pin: str) -> str:
    """The hover's extra line for a pin whose cables are inside a collapsed
    subgraph (a param's `base` stub a desk template sets): which node holds
    them; "" when none is hidden."""
    held = sorted({c.inside for c in view.cables
                   if c.dst_port == pin and c.inside and not is_open(st, c.inside)})
    names = [view.node(nid).label if view.node(nid) is not None else nid for nid in held]
    return "".join(f"\nset by desk {n} (collapsed: + shows it)" for n in names)


def shown(st: dict, n: graphmodel.VNode) -> list[graphmodel.VPort]:
    """The ports node `n` draws: none while it is collapsed;
    expanded, `graphmodel.visible` with this page's state."""
    if collapsed(st, n.id):
        return []
    return graphmodel.visible(n, st["unfolded"])


def forget(panel, view: graphmodel.View) -> None:
    """The tidy: every position of `view`'s nodes forgotten on this panel,
    over the loadable patch's map and the meta controller's. The panel's own layout: no
    undo step, and no other panel's positions move."""
    own = own_layout(panel)
    ids = [n.id for n in view.nodes]
    for m in _maps(panel):
        if m is not None:
            own.forget(m, ids)


TIDIED = "laid out {n} nodes"
TIDIED_IDLE = " · {i} idle off the canvas"
ALREADY_TIDY = "already tidy"


def laid_out(st: dict, view: graphmodel.View, stored=None) -> ui_graph_layout.Layout:
    """`ui_graph_layout.layout` with this page's state: a collapsed node its
    title and lines, an expanded one its ports, the idle nodes brought
    on (`reveal_node`) under the rest; a node the preset only view hides takes no room (a
    folded group's member still does: its group's node sits where it is)."""
    hidden = (frozenset(st.get("hide", ())) - frozenset(graphmodel.folded(view))
              - frozenset(graphmodel.folded_clusters(view)))
    return ui_graph_layout.layout(
        view, stored, st["unfolded"], collapsed=lambda nid: collapsed(st, nid),
        revealed=st.get("revealed", ()),
        shown=lambda nid: nid not in hidden)


def layout_of(st: dict, view: graphmodel.View, stored=None) -> dict:
    """`laid_out`'s node positions."""
    return laid_out(st, view, stored).nodes


def tidied(view: graphmodel.View) -> str:
    """What a tidy that did something says: the nodes it laid out (the
    drawn ones) and how many idle ones it left off."""
    shown = [n for n in view.nodes if not n.idle]
    said = TIDIED.format(n=len(shown))
    idle = len(view.nodes) - len(shown)
    return said + (TIDIED_IDLE.format(i=idle) if idle else "")


def tidy(panel, st: dict, view: graphmodel.View) -> str:
    """The head's **tidy** (it always does something you can
    see, or says why not): every position on the
    canvas forgotten (`forget`, this panel's alone), every node laid out again
    by its cables at the size it has — and the head says
    what it did (`tidied`: "laid out 36 nodes · 12 idle off the
    canvas"), or "already tidy" when nothing
    moved. Which nodes are expanded is left as it is. The canvas itself does not move: the zoom and the
    place you are looking at are yours, and a tidy under them lays the
    nodes out where they were laid out before."""
    before = dict(st["applied"])
    forget(panel, view)
    st["sat"] = {}                          # the layout's own places go too
    auto = layout_of(st, view)
    moved = sum(1 for n in view.nodes if drawn_node(st, n) and (
                before.get(n.id) is None or tuple(round(v) for v in before[n.id])
                != tuple(round(v) for v in auto.get(n.id, (0.0, 0.0)))))
    said = tidied(view) if moved else ALREADY_TIDY
    st["note"], st["said"] = "", said
    return said


# ---------------------------------------------------------------- Turbo Tidy's flames
#
# A handful of embers rise off the chip while the pointer
# is on it — born white-hot along its foot, cooling through orange to red
# as they climb, shrink and fade — and a burst of them on a click. Drawn
# over the chip on the head's own draw list; nothing else reads them.

FLAME_RATE = 140.0          # embers a second while hovered
FLAME_BURST = 60            # embers a click throws
FLAME_LIFE = (0.45, 0.95)   # seconds an ember lives
FLAME_RISE = (70.0, 170.0)  # px a second it climbs at birth
FLAME_SWAY = 22.0           # px a second it drifts side to side
FLAME_SIZE = (0.14, 0.30)   # its radius at birth, as a share of the chip's height
FLAME_TAIL = 4              # circles in an ember's tongue, tapering ahead along its way
FLAME_TAIL_S = 0.035        # seconds of travel the tongue spans
FLAME_MAX = 400             # embers at most at once
# its colour as it ages: white-hot, yellow, orange, red, then gone (rgb at an age 0…1)
FLAME_RGB = ((0.0, (1.00, 0.97, 0.80)), (0.18, (1.00, 0.82, 0.25)),
             (0.45, (1.00, 0.45, 0.05)), (0.75, (0.80, 0.12, 0.04)),
             (1.0, (0.35, 0.05, 0.05)))
FLAME_GLOW = (1.00, 0.40, 0.05)   # the chip's own glow under the embers
FLAME_GLOW_ALPHA = 0.22


def flame_rgb(age: float) -> tuple[float, float, float]:
    """An ember's colour at `age` (0 born … 1 gone), between `FLAME_RGB`'s stops."""
    age = max(0.0, min(1.0, age))
    for (a0, c0), (a1, c1) in itertools.pairwise(FLAME_RGB):
        if age <= a1:
            t = (age - a0) / (a1 - a0) if a1 > a0 else 0.0
            return (c0[0] + (c1[0] - c0[0]) * t, c0[1] + (c1[1] - c0[1]) * t,
                    c0[2] + (c1[2] - c0[2]) * t)
    return FLAME_RGB[-1][1]


@dataclasses.dataclass
class Flames:
    """Turbo Tidy's embers: each [x, y, vx, vy, age, life, radius, phase] in
    screen px; `heat` (0…1) how lit the chip is, easing in and out;
    `burst` how many embers the next step throws at once."""

    embers: list = dataclasses.field(default_factory=list)
    heat: float = 0.0
    burst: int = 0
    owed: float = 0.0
    rng: random.Random = dataclasses.field(default_factory=lambda: random.Random(7))
    lo: imgui.ImVec2 | None = None      # the chip, as last stepped (screen px)
    hi: imgui.ImVec2 | None = None

    def step(self, lo, hi, hot: bool, dt: float) -> None:
        """Age, move and cull the embers by `dt` seconds; while `hot`, new
        ones born along the chip (`lo`–`hi`, screen px) at `FLAME_RATE`."""
        dt = max(0.0, min(dt, 0.1))
        self.heat = max(0.0, min(1.0, self.heat + (dt * 6.0 if hot else -dt * 3.0)))
        h = max(1.0, hi.y - lo.y)
        born = self.burst
        self.burst = 0
        if hot:
            self.owed += FLAME_RATE * dt
            born += int(self.owed)
            self.owed -= int(self.owed)
        r = self.rng
        for _ in range(min(born, FLAME_MAX - len(self.embers))):
            x = r.uniform(lo.x + 2.0, hi.x - 2.0)
            y = r.uniform(lo.y - h * 0.05, lo.y + h * 0.3)     # off its top: the words clear
            self.embers.append([x, y, r.uniform(-FLAME_SWAY, FLAME_SWAY),
                                -r.uniform(*FLAME_RISE), 0.0, r.uniform(*FLAME_LIFE),
                                h * r.uniform(*FLAME_SIZE), r.uniform(0.0, math.tau)])
        keep = []
        for e in self.embers:
            e[4] += dt
            if e[4] >= e[5]:
                continue
            e[7] += dt * 9.0
            e[0] += (e[2] + math.sin(e[7]) * FLAME_SWAY) * dt
            e[1] += e[3] * dt
            e[3] *= 1.0 - 0.6 * dt          # (rising slower as it cools)
            keep.append(e)
        self.embers = keep
        self.lo, self.hi = lo, hi

    def draw(self, dl) -> None:
        """The chip's glow, then every ember: older (redder, smaller,
        fainter) first, so the hot ones burn on top."""
        if self.heat > 0.0 and self.lo is not None and self.hi is not None:
            g = FLAME_GLOW
            for k, grow in enumerate((10.0, 5.0, 1.0)):
                a = FLAME_GLOW_ALPHA * self.heat * (k + 1) / 3
                dl.add_rect_filled(imgui.ImVec2(self.lo.x - grow, self.lo.y - grow),
                                   imgui.ImVec2(self.hi.x + grow, self.hi.y + grow),
                                   ui.u32(imgui.ImVec4(*g, a)), 999.0)
        for e in sorted(self.embers, key=lambda e: -e[4] / e[5]):
            age = e[4] / e[5]
            rgb = flame_rgb(age)
            alpha = (1.0 - age) ** 1.3
            rad = e[6] * (1.0 - 0.7 * age)
            dl.add_circle_filled(imgui.ImVec2(e[0], e[1]), rad * 2.2,
                                 ui.u32(imgui.ImVec4(*rgb, alpha * 0.12)))
            for k in range(FLAME_TAIL, -1, -1):     # a tongue: broad below, its tip ahead
                back = k / FLAME_TAIL
                c = imgui.ImVec2(e[0] + e[2] * FLAME_TAIL_S * back,
                                 e[1] + e[3] * FLAME_TAIL_S * back * 1.6)
                dl.add_circle_filled(c, rad * (1.0 - 0.75 * back),
                                     ui.u32(imgui.ImVec4(*rgb, alpha * (0.85 - 0.45 * back))))


def flames(st: dict) -> Flames:
    """The page's Turbo Tidy embers (`Flames`), made on first ask."""
    f = st.get("flames")
    if not isinstance(f, Flames):
        f = st["flames"] = Flames()
    return f


# ---------------------------------------------------------------- the page

@contextmanager
def _dimmed(panel):
    """Disabled while a desk control is picked (`Panel._draw`): GRAPH's own
    head and canvas. The pane dims its bodies itself (`ui_pane._body`), and
    its headers stay live."""
    on = getattr(panel, "_picking", False)
    if on:
        imgui.begin_disabled()
    try:
        yield
    finally:
        if on:
            imgui.end_disabled()


def band_height(avail_h: float, section: bool) -> float:
    """The narrow page's band: `BELOW_H` for the selection, or with a
    section shown all but `CANVAS_MIN` of the page, so the section reads as
    its page did (with no rail, the desk's narrow panel
    has only this)."""
    return max(BELOW_H, avail_h - CANVAS_MIN) if section else BELOW_H


def page(panel, dt: float) -> None:
    t0 = time.perf_counter()
    view = view_of(panel)
    st = _state(panel)
    if view is None:            # no canvas without a router; the sections all the same
        client = ui_client.of(panel)
        _top_bar(panel, False, bool(ui_nav.value(panel, "ui.side")), True, 0.0)
        imgui.push_text_wrap_pos(0.0)
        imgui.text_disabled((client.graph_refused if client is not None else "") or "no router attached")
        imgui.pop_text_wrap_pos()
        st["sel_page"] = None
        if st["machine"] is None:
            st["machine"] = machine_of(panel)
        if imgui.begin_child("##graph.side", imgui.ImVec2(0, 0)):
            ui_pane.draw(panel, st, dt, None)
        imgui.end_child()
        return
    st["hide"] = hidden_ids(st, view)       # before anything asks `drawn_node`
    _fit_on_a_load(panel, st, view)
    sel = _selection(st, view)
    # Esc closes a channel's source picker, else the details: nothing selected
    if sel is not None and escaped() and not ui_ribbon.holding(panel) and not ui_media.close_picker(panel):
        st["deselect"], sel = True, None
    publish(panel, st, sel)
    # the one node selected, if it is a page node: the section its selection shows
    one = sel[1] if sel is not None and sel[0] == "node" else None
    st["sel_page"] = (page_node(one) if one is not None
                      and getattr(panel, "graph_selected", None) == one.id else None)
    picked = st.pop("canvas_pick", False) and sel is not None
    if picked or (st["sel_page"] is not None and ui_pane.showing(panel) == ui_pane.SELECTION
                  and not _asked(st)):
        ui_pane.show(panel, ui_pane.SELECTION)  # what the click picked (a page node: its page)
    _costs(panel, st, view, dt)                 # the gpu cost marks, only while lit
    # beside the canvas (a wide page) the rail at its left and the side pane
    # at its right are the page's whole height, and the canvas lies between
    # the rail and the page's right edge; a narrow page has the cards as a
    # head along its top and the pane under the canvas
    page_size = imgui.get_content_region_avail()
    wide = st["beside"] or page_size.x >= WIDE
    if st["machine"] is None:                   # asked until a library is attached
        st["machine"] = machine_of(panel)
    if st["side_w"] is None or (st["machine"] is not None and not st.get("side_read")
                                and not st.get("side_drag")):
        # this Mac's width, asked once the machine is known (the default until then)
        st["side_read"] = st["machine"] is not None
        st["side_w"] = (read_side(st["machine"]) if st["machine"] is not None else None) or SIDE_W
        for target, key in (("ui.side", "side_open"), ("ui.rail", "rail_open")):
            kept = read_open(st["machine"], key) if st["machine"] is not None else None
            if kept is not None:
                ui_nav.put(panel, target, kept)
            st[f"{key}_kept"] = kept
        for key in ("side_t", "rail_t"):    # as this Mac left them, with no slide to there
            st.pop(key, None)
    up = bool(ui_nav.value(panel, "ui.side"))
    rail_up = bool(ui_nav.value(panel, "ui.rail"))
    for key, now in (("side_open", up), ("rail_open", rail_up)):
        kept = st.get(f"{key}_kept")
        if st.get("side_read") and now != kept and (now or kept is not None):
            write_open(st["machine"], now, key)   # shut or opened since: this Mac's, as the width is
            st[f"{key}_kept"] = now
    cards = head_cards(panel, st, view, True, page_size.x)
    if wide:
        # down the rail, what is played by hand first: the meta controller's cards
        cards = [c for c in cards if c.right] + [c for c in cards if not c.right]
        rail_t, side_t = _slide(st, "rail_t", rail_up, dt), _slide(st, "side_t", up, dt)
        rail_open_w = rail_width(cards, True)
        rail_w = rail_width(cards, False)
        rail_w = float(round(rail_w + (rail_open_w - rail_w) * rail_t))   # (whole px: sharp text)
        st["rail_takes"] = rail_width(cards, rail_up)
        _top_bar(panel, wide, up, rail_up, rail_width(cards, False))
    else:
        st.pop("rail_t", None)
        st.pop("side_t", None)
        rail_t, side_t, rail_w, rail_open_w = 0.0, 1.0 if up else 0.0, 0.0, 0.0
        st["rail_takes"] = 0.0
        _top_bar(panel, wide, up, rail_up, 0.0)
        with _dimmed(panel):
            _head(panel, st, cards)
    avail = imgui.get_content_region_avail()
    # (the frame's width is clamped to the canvas; the remembered one is not,
    # so a narrow window never shrinks what a wide one was set to)
    side = side_width(st["side_w"], avail.x)
    # the canvas is the page's whole size whatever the rail and the side pane
    # do: both lie over it, and the page's ground with them (to the rail's
    # edge, whose own padding is its gap, and from `TEMPO_GAP` clear of the
    # pane), so what shows of it is a surface of its own between the two. Its picture never moves while they slide, and
    # the node editor never sees its canvas change size for them (it
    # re-centres its view when it does: no `CanvasSizeMode` keeps the
    # top-left). What does change the size (a window) is `keep_corner`'s.
    origin = imgui.get_cursor_screen_pos()
    drawn = side_t > 0.0 if wide else up    # the pane itself, not its button alone
    if drawn:
        pos, size = details_rect((origin.x, origin.y), (avail.x, avail.y), wide, side,
                                 band_height(avail.y, ui_pane.showing(panel) != ui_pane.SELECTION))
        if wide:
            # at rest it stands `RAIL_PAD` in from the page's edge, as the rail's
            # cards do from theirs, and `TEMPO_GAP` clear of the canvas; it
            # slides the whole of that, so the canvas's edge reaches the page's
            # as the last of it leaves (whole pixels)
            takes = size[0] + TEMPO_GAP + RAIL_PAD
            st["pane_takes"] = ("beside", takes if up else 0.0)
            pos = (pos[0] - RAIL_PAD + float(round((1.0 - side_t) * takes)), pos[1])
        else:
            st["pane_takes"] = ("below", size[1])
    else:                                       # shut: all the canvas, and a px of pane for the flow
        pos, size = (origin.x + avail.x - 1.0, origin.y), (1.0, 1.0)
        st["pane_takes"] = ("beside", 0.0)
    rail = ((origin.x, origin.y), (rail_w, avail.y)) if wide else None
    # what shows of the canvas between them, left edge and right, screen x
    show_x0 = origin.x + (rail_w if wide else 0.0)   # (the rail's own padding is its gap)
    show_x1 = origin.x + max(avail.x, 80.0)
    if wide and drawn:
        show_x1 = min(show_x1, pos[0] - TEMPO_GAP)
    # the node editor still sees a right-click over the details (they lie on
    # its canvas): noted here, before it draws, so `_menus` opens no graph
    # menu there and the control's own Learn menu opens
    mouse = imgui.get_mouse_pos()
    st["details_rect"] = (pos, size)
    st["over_details"] = (not show_x0 <= mouse.x < show_x1) or (
        pos[0] <= mouse.x < pos[0] + size[0] and pos[1] <= mouse.y < pos[1] + size[1])
    canvas = imgui.ImVec2(max(avail.x, 80.0), max(avail.y, 80.0))
    # where the canvas is and whose draw list it lands on, for
    # `replay.grab` (`panel:graph`): the page window's own list carries the
    # backdrop, the editor and its nodes; the side pane below is a child
    # (its decorations' indices on this list are added at the page's end)
    fbs = imgui.get_io().display_framebuffer_scale
    panel.canvas_px = ((float(origin.x), float(origin.y)), (float(canvas.x), float(canvas.y)),
                       (float(fbs.x), float(fbs.y)), imgui.internal.get_current_window().name)
    # (the part of the canvas neither lies over, as the inset's)
    free = (show_x0, origin.y)
    clear = (show_x1 - show_x0, canvas.y - (size[1] if up and not wide else 0.0))
    panel.canvas_free = (*free, *clear)      # where a drawer may lie (ui_env)
    shown = _backdrop(panel, st, (origin.x, origin.y), (canvas.x, canvas.y))
    _scroll(st, (origin.x, origin.y), (canvas.x, canvas.y), panel)
    with _dimmed(panel):
        _canvas(panel, st, view, canvas, canvas_look(panel)[1] if shown else 0.0)
    _note_pick(panel, st, (origin.x, origin.y), (canvas.x, canvas.y))
    # off air: the red frame and what is on air's inset, in the canvas's corner, left
    # of the pane beside it, above the band under it (a narrow page)
    page_list = imgui.get_window_draw_list()
    i0 = page_list.idx_buffer.size()         # (`replay` cuts these out, with the pane's ground)
    _monitor(panel, free, clear)
    # the canvas is a surface as the rail and the pane are: framed with the
    # same round corners (all four, or the top two over the band under it).
    # The frame, the rail's ground and the pane's are drawn here rather
    # than by the children. On the page's list they would be in the
    # canvas's picture, as a child's scrollbar would (imgui draws that on
    # the parent's list inside `begin_child`), so the indices they take are
    # noted for `replay` to cut out
    style = imgui.get_style()
    ground = imgui.get_color_u32(imgui.Col_.window_bg)
    for x0, x1 in ((origin.x - 1.0, show_x0), (show_x1, origin.x + canvas.x + 1.0)):
        if x1 > x0 + 1.0:           # the page's ground, under the rail or the pane and its gap
            page_list.add_rect_filled(imgui.ImVec2(x0, origin.y - 1.0),
                                      imgui.ImVec2(x1, origin.y + canvas.y + 1.0), ground)
    # (its right corners square off over the last of the pane's slide: at the
    # page's edge they are square)
    r = style.child_rounding
    _round_frame(page_list, free, (show_x1, origin.y + clear[1]), r, bottom=wide,
                 right=min(max(origin.x + canvas.x - show_x1, 0.0), r))
    if rail is not None:
        with _dimmed(panel):
            _rail(panel, st, cards, *rail, rail_up, rail_open_w - 2 * RAIL_PAD)
    # the pane: its bottom is the canvas's, so the page ends where it did.
    # Beside the canvas it has four round corners, as its button has while
    # it is shut; under the canvas (a narrow page) it is a square band
    imgui.set_cursor_screen_pos(imgui.ImVec2(*pos))
    a, b = imgui.ImVec2(*pos), imgui.ImVec2(pos[0] + size[0], pos[1] + size[1])
    if up and not wide:
        r, corners = 0.0, imgui.ImDrawFlags_.round_corners_none
    else:
        r, corners = style.child_rounding, imgui.ImDrawFlags_.round_corners_all
    if drawn:
        page_list.add_rect_filled(a, b, imgui.get_color_u32(imgui.Col_.window_bg), r, corners)
        page_list.add_rect(a, b, imgui.get_color_u32(imgui.Col_.border), r,
                           style.child_border_size, corners)
    imgui.push_style_color(imgui.Col_.child_bg, imgui.ImVec4(0, 0, 0, 0))
    imgui.push_style_color(imgui.Col_.border, imgui.ImVec4(0, 0, 0, 0))
    opened = imgui.begin_child("##graph.side", imgui.ImVec2(*size), imgui.ChildFlags_.borders,
                               0 if drawn else imgui.WindowFlags_.no_scrollbar)
    imgui.pop_style_color()
    omit = (i0, page_list.idx_buffer.size())
    st["pane_window"] = imgui.internal.get_current_window().name   # (the tests find it by it)
    if opened and drawn:
        if wide:                        # the grip on the column's left edge, then the details
            _grip(st, pos, size, avail.x, side)
            imgui.indent(GRIP_W)
        # the one view: the selection's details, or a section
        home = home_page(sel[1]) if sel is not None and sel[0] == "node" else None
        ui_pane.draw(panel, st, dt,
                     (lambda: _side(panel, st, view, sel)) if sel else None,
                     sel_words(sel), home[0] if home else None, 0.0)
    if not (opened and drawn):
        ui_pane.undrawn(st)
    imgui.end_child()
    _settle_take_over(st)
    imgui.pop_style_color()
    panel.canvas_px = (*panel.canvas_px[:4], omit)
    times = st["times"]
    times.append(time.perf_counter() - t0)
    del times[:-TIMES]
    _arrive(panel, st)


def _round_frame(dl, lo: tuple[float, float], hi: tuple[float, float], r: float,
                 bottom: bool = True, right: float | None = None) -> None:
    """Round the corners of what is drawn in the rect `lo`–`hi` and frame
    it: the page's ground laid over each corner outside a quarter circle
    (the canvas's picture is square, and nothing clips it), then the border
    round the whole. The radius is `r`; `right` is the right two corners'
    (None: `r`; 0: square, where the rect runs to the page's edge), and
    `bottom` false leaves the lower two square."""
    ground = imgui.get_color_u32(imgui.Col_.window_bg)
    (x0, y0), (x1, y1) = lo, hi
    rr = r if right is None else right
    steps = [k * math.pi / 2 / ROUND_STEPS for k in range(ROUND_STEPS + 1)]
    outline: list[imgui.ImVec2] = []
    # each corner, clockwise from the top left: where it is, the way in from it, its radius
    for cx, cy, sx, sy, cr in ((x0, y0, 1, 1, r), (x1, y0, -1, 1, rr),
                               (x1, y1, -1, -1, rr if bottom else 0.0),
                               (x0, y1, 1, -1, r if bottom else 0.0)):
        if cr <= 0.5:
            outline.append(imgui.ImVec2(cx, cy))
            continue
        mid = (cx + sx * cr, cy + sy * cr)
        arc = [imgui.ImVec2(mid[0] - sx * cr * math.cos(t), mid[1] - sy * cr * math.sin(t))
               for t in steps]
        out = imgui.ImVec2(cx - sx, cy - sy)        # a pixel past the corner: the square frame's too
        # past the arc's two ends, along the edges, so no sliver of the square frame shows
        pts = [imgui.ImVec2(cx - sx, mid[1]), *arc, imgui.ImVec2(mid[0], cy - sy)]
        for p, q in itertools.pairwise(pts):
            dl.add_triangle_filled(out, p, q, ground)
        outline += arc if sx * sy > 0 else arc[::-1]    # (the arc runs from its side edge: clockwise)
    dl.add_polyline(outline, imgui.get_color_u32(imgui.Col_.border),
                    imgui.get_style().child_border_size, imgui.ImDrawFlags_.closed)


SLIDE_RATE = 45.0        # the rail's and the side pane's slide: a critically damped spring's
                         # angular rate, 1/s (99% of the way in about 6.6 / rate seconds)
SLIDE_NEAR = 1e-3        # …at rest this near where it is going, of its whole travel
ROUND_STEPS = 8          # the segments of a corner's quarter circle (`_round_frame`)


def _menu_up() -> bool:
    """A menu (or any other popup) is open over the window.

    imgui's hover tests know nothing about what is drawn on top: both
    `is_mouse_hovering_rect` and the node editor's `get_hovered_link` /
    `get_hovered_pin` / `get_hovered_node` answer for whatever lies under
    the pointer in the CANVAS, panel or no panel. There is no z-index and
    no pointer-events here, so each canvas path that reads the pointer has
    to ask this itself: the click, the wheel, the width grip, Esc, Delete,
    and the hover words (`_hover`), whose tooltip is drawn in the
    foreground and so lands ON TOP of the very menu that should have
    swallowed the pointer.
    """
    return imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id)


def _note_pick(panel, st: dict, origin, size) -> None:
    """A left click on the canvas — pressed there and let go, not over the
    pane, no menu open, no desk control picked — asks the next frame to
    show the selection, once the editor holds what the click picked
    (`page`; a click that leaves nothing selected leaves the view as it
    is). A selection by code (`select_id`) is no click:
    the section being worked in stays."""
    m = imgui.get_mouse_pos()
    if imgui.is_mouse_clicked(0):
        st["canvas_press"] = (
            origin[0] <= m.x < origin[0] + size[0] and origin[1] <= m.y < origin[1] + size[1]
            and not st.get("over_details") and not getattr(panel, "_picking", False)
            and not _menu_up())
    if imgui.is_mouse_released(0) and st.pop("canvas_press", False):
        st["canvas_pick"] = True


def pinch_wheel(magnification: float) -> float:
    """A pinch's magnification as the editor's smooth-zoom wheel: the
    editor zooms by `smooth_zoom_power` (1.1) per unit of wheel, so the
    picture grows by just what the fingers spread."""
    return math.log(max(1.0 + magnification, 0.05)) / math.log(1.1)


PAD_WHEEL = 120.0   # wheel units a sweep of the whole trackpad is worth


def pad_pan(g: multitouch.Gesture, natural: bool) -> tuple[float, float]:
    """A gesture's centroid move as the wheel units `scroll_pan` takes, so raw
    contacts pan by the same path a two-finger scroll does: (wheel, wheel_h).

    The picture follows the fingers, which is what the wheel does under natural
    scrolling; with that off the wheel goes the other way, and so does this, so
    the canvas never moves against every other surface on the machine. Pad y
    grows away from the hand, where a scroll's does not.
    """
    way = 1.0 if natural else -1.0
    return -g.dy * PAD_WHEEL * way, g.dx * PAD_WHEEL * way


def scroll_pan(st: dict, wheel: float, wheel_h: float, zoom: float, cmd: bool) -> bool:
    """Two fingers on the trackpad (or a mouse's wheel) over the canvas:
    the canvas panned by them — `st["pan"]`, in canvas units (`zoom` of
    them a screen pixel), the picture following the fingers as a page
    scrolls — unless ⌘ is held, when the wheel is the editor's zoom. True
    when it panned (the wheel is then the page's, not the editor's)."""
    if cmd or not (wheel or wheel_h):
        return False
    k = PAN_PX * max(zoom, 1e-3)
    px, py = st["pan"]
    st["pan"] = (px + wheel_h * k, py + wheel * k)
    return True


def panned(st: dict) -> tuple[float, float]:
    """The pan every position is moved by: `st["pan"]` in whole canvas
    units. The editor floors a position it is given, so a fractional pan
    would read back as a drag and be saved — every node creeping a unit a
    frame."""
    px, py = st["pan"]
    return float(round(px)), float(round(py))


def _zoom_now(st: dict) -> float:
    """The editor's zoom as it stands — last frame's, since the editor is not
    open yet when the wheel is read."""
    if st.get("editor") is None:
        return 1.0
    ed.set_current_editor(st["editor"])
    return ed.get_current_zoom() or 1.0


def _scroll(st: dict, origin, size, panel=None) -> None:
    """The wheel this frame over the canvas (not its details, no popup
    open) → `scroll_pan`; a panning wheel is taken from imgui before the
    editor opens, so the editor does not zoom on it too. A pinch made
    while a popup is open is offered to the shape atlas (`ui_shape_map.offer_pinch`).

    With the config's ``trackpad.multitouch`` on and fingers down, the contacts themselves
    say instead (`multitouch`), so the canvas pans and zooms in the one frame
    and the recognizer's reading of the same fingers is dropped. ⌘ is not
    theirs: it keeps the wheel on the editor's zoom, as it does with the flag
    off, so the one key the canvas reserves means the same either way.
    """
    io = imgui.get_io()
    m = imgui.get_mouse_pos()
    over = (origin[0] <= m.x < origin[0] + size[0] and origin[1] <= m.y < origin[1] + size[1])
    spread = pinch.take()
    gesture = multitouch.take()                 # drained every frame, so none lands late
    if (not over or st.get("over_details")
            or _menu_up()):
        if panel is not None:
            ui_shape_map.offer_pinch(panel, spread)
        return
    cmd = io.key_ctrl or io.key_super
    if multitouch.touching() and not cmd:
        # the fingers themselves, so the canvas pans and zooms together. The
        # recognizer is still making a scroll or a magnify of the same fingers:
        # that reading is dropped, or the canvas would move twice.
        # ⌘ is left to the wheel below, which is the editor's zoom either way
        io.mouse_wheel = io.mouse_wheel_h = 0.0
        if gesture is not None:
            scroll_pan(st, *pad_pan(gesture, pinch.natural()), _zoom_now(st), cmd=False)
            if gesture.zoom:                    # the editor's zoom, at the cursor
                io.mouse_wheel = pinch_wheel(math.expm1(gesture.zoom))
        return
    if spread:                                  # a pinch: the editor's zoom, at the cursor
        io.mouse_wheel, io.mouse_wheel_h = pinch_wheel(spread), 0.0
        return
    zoom = _zoom_now(st)
    if scroll_pan(st, io.mouse_wheel, io.mouse_wheel_h, zoom, cmd):
        io.mouse_wheel = io.mouse_wheel_h = 0.0
    else:
        io.mouse_wheel_h = 0.0                  # ⌘: the editor zooms, never sideways


def details_rect(origin: tuple[float, float], avail: tuple[float, float],
                 wide: bool, side_w: float = SIDE_W, band_h: float = BELOW_H,
                 ) -> tuple[tuple[float, float], tuple[float, float]]:
    """Where the pane is laid over the canvas (screen position, size): a
    `side_w` column on its right edge when `wide`, else a `band_h` band
    along its bottom. The canvas keeps its size underneath."""
    (x, y), (w, h) = origin, avail
    if wide:
        return (x + w - side_w, y), (side_w, h)
    return (x, y + h - band_h), (w, band_h)


def side_width(wanted: float, avail_w: float) -> float:
    """The side column's width on a page `avail_w` wide: `wanted`, held
    between `SIDE_MIN` and what leaves `CANVAS_MIN` of canvas — and never
    under `SIDE_MIN`, whatever the page (a page too narrow for both is one
    the details go below on anyway)."""
    return max(SIDE_MIN, min(float(wanted), avail_w - CANVAS_MIN))


def machine_of(panel) -> str | None:
    """The folder this Mac's own files are kept in (the library's lines,
    ``machine``), where the side column's width is remembered; None with no
    library."""
    client = ui_client.of(panel)
    got = client.lines(dirty=False) if client is not None else None
    return got.get("machine") if got else None


def read_side(machine) -> float | None:
    """This Mac's remembered side width (the panel's settings,
    ``graph.side_w``), or None: none kept, or a value that
    is not a number. Never raises; a bad file costs only the memory."""
    try:
        w = ui_pane.read_doc(machine)["graph"]["side_w"]
    except (KeyError, TypeError):
        return None
    return float(w) if isinstance(w, (int, float)) and not isinstance(w, bool) else None


def read_open(machine, key: str = "side_open") -> bool | None:
    """Whether this Mac left the side pane open (the panel's settings,
    ``graph.side_open``) — or the rail, `key` ``rail_open`` — or None: no
    such key or a value that is no true or false. Never raises."""
    try:
        on = ui_pane.read_doc(machine)["graph"][key]
    except (KeyError, TypeError):
        return None
    return on if isinstance(on, bool) else None


def _keep(machine, key: str, value) -> None:
    """Remember `value` as ``graph.<key>`` in the panel's settings on this
    Mac, keeping whatever else they hold; a write that fails says so on
    stderr and costs only the memory."""
    graph = ui_pane.read_doc(machine).get("graph")
    ui_pane.write_key(machine, "graph", {**(graph if isinstance(graph, dict) else {}), key: value})


def write_side(machine, side_w: float) -> None:
    """Remember the side column's width for this Mac (`_keep`)."""
    _keep(machine, "side_w", round(float(side_w), 1))


def write_open(machine, on: bool, key: str = "side_open") -> None:
    """Remember whether the side pane (or the rail, `key` ``rail_open``) is
    open for this Mac (`_keep`)."""
    _keep(machine, key, bool(on))


def _grip(st: dict, pos: tuple[float, float], size: tuple[float, float], avail_w: float,
          side: float) -> None:
    """The side column's drag grip: its left edge, `GRIP_W` wide, the
    column's height. Called inside the column's child but submits no item
    — a hit test of its own on the mouse (an item pinned
    to the column's top grew the child's content by its scroll every
    frame, once the sections made the column scroll, and its hit box left
    the drawn edge). Pressed on, the column follows the mouse
    (`side_width` keeps it in range) until let go, when the width is
    written for this Mac. A faint line while hovered or held, and the
    east-west cursor."""
    m = imgui.get_mouse_pos()
    over = (pos[0] <= m.x < pos[0] + GRIP_W and pos[1] <= m.y < pos[1] + size[1]
            and imgui.is_window_hovered(imgui.HoveredFlags_.child_windows)
            and not _menu_up())
    if over and imgui.is_mouse_clicked(0):
        st["side_drag"] = True
    held = bool(st.get("side_drag"))
    if held and imgui.is_mouse_down(0):
        st["side_w"] = side_width(side - imgui.get_io().mouse_delta.x, avail_w)
    elif held:
        st["side_drag"] = held = False
        machine = st.get("machine")
        if machine is not None:
            write_side(machine, st["side_w"])
    if over or held:
        imgui.set_mouse_cursor(imgui.MouseCursor_.resize_ew)
        x = pos[0] + GRIP_W / 2
        imgui.get_window_draw_list().add_line(
            imgui.ImVec2(x, pos[1]), imgui.ImVec2(x, pos[1] + size[1]),
            imgui.get_color_u32(imgui.Col_.separator_active if held
                                else imgui.Col_.separator_hovered), 2.0)


def select_node(panel, name: str) -> None:
    """Select frame node `name` (OUTPUT's "open on GRAPH":
    `output.2`, `output.all`) and centre it on the canvas next frame."""
    select_id(panel, f"render:{name}")


def select_id(panel, nid: str) -> None:
    """Select canvas node `nid` — `Panel.graph_selected`'s form: a frame
    node's `render:acid.2`, a modifier's own id — and centre it on the
    canvas next frame (`_select`): the one request path, `select_node`'s
    and `Panel.select_graph_node`'s. The canvas is always drawn, so the
    pane's view stays where it is: a section being worked in is not thrown away."""
    _state(panel)["select_node"] = nid


# ---------------------------------------------------------------- the selection, published

def publish(panel, st: dict, sel) -> None:
    """The canvas's selection on the panel (`Panel.
    graph_selected`, `graph_selected_at`), for whoever is not this view —
    a controller's node mode, the side pane — and in the engine, as the
    panel client's (`select`), for every other client. The one
    selected node's id when `sel` is a node and it is the only node
    selected; None for nothing, a cable, a bundle, a group or several
    nodes. Written each frame the panel draws (GRAPH is
    always drawn; a deleted node is gone from the view, so the next frame
    publishes None), so it is live but while the panel is hidden, when it
    is as of the last frame drawn — until `settle` sees a loadable patch land
    without the node. `graph_selected_at` is imgui's frame count when
    the value last changed."""
    nid = None
    if sel is not None and sel[0] == "node" and len(selected_ids(st)) == 1:
        nid = sel[1].id
    if nid != getattr(panel, "graph_selected", None):
        panel.graph_selected = nid
        panel.graph_selected_at = imgui.get_frame_count()
    _published(panel, nid)


def _published(panel, nid: str | None) -> None:
    """The selection as the engine holds it, the panel client's own (`select`),
    sent while the engine's differs: a select refused or not yet landed is
    sent again. A panel its host gave no client publishes none."""
    client = panel.__dict__.get("client")
    if client is not None and client.api.selection(client.me.id) != nid:
        client.send(Command("select", nid or ""))


def settle(panel) -> None:
    """Every frame, panel hidden or not (`Panel._draw`): the deck's graph epoch
    moves with a load or a new (and a graph edit) —
    seen to have moved, a published node the loadable patch no longer holds
    (`still_held`) is let go of, so a load on the PRESETS page does not
    leave a controller on a node that is gone. One epoch read a frame
    (`ui_client.PanelClient.graph_epoch`); the node is asked of only when it moved."""
    st = panel.__dict__.get(STATE)
    nid = getattr(panel, "graph_selected", None)
    client = ui_client.of(panel)
    if st is None or client is None:
        return
    epoch = client.graph_epoch()
    if epoch < 0 or epoch == st.get("spec_seen"):
        return                          # (below 0: not heard yet)
    held = still_held(panel, nid) if nid is not None else True
    if held is None:
        return                          # not heard yet: this epoch is looked at again next frame
    st["spec_seen"] = epoch
    if not held:
        panel.graph_selected = None
        panel.graph_selected_at = imgui.get_frame_count()
        _published(panel, None)


def still_held(panel, nid: str) -> bool | None:
    """Does the loadable patch as it now stands hold canvas node `nid`
    (`ui_client.PanelClient.holds`): a frame node (`render:…`) its graph
    names, a modifier (`mod.N`, `modifiers.next_id`) the table holds; any
    other node — a device's, a lane's, a group's — is not the loadable
    patch's and stays. True with no client; None while not heard yet."""
    client = ui_client.of(panel)
    return client is None or client.holds(nid)


def node_params(panel, nid: str) -> list[str]:
    """The registry ids under canvas node `nid` (`Panel.graph_selected_params`):
    the params read's ``node`` rule (`PanelClient.params`), as its side-panel
    header says (an effect's one set, whatever slots it has)."""
    client = ui_client.of(panel)
    return [] if client is None else [r["id"] for r in client.params("node", node=nid)]


def escaped() -> bool:
    """Esc pressed this frame, and nothing else wants it: no text field
    being typed in, no popup open (imgui closes that on Esc itself), and the
    player screen, drawn first, did not take it, nor does a shape console
    hold the keyboard (Esc is its to let go with)."""
    return (imgui.is_key_pressed(imgui.Key.escape, False)
            and not imgui.get_io().want_text_input
            and not _menu_up()
            and not ui_players.took_escape()
            and not ui_shape_map.holding())


DELETE_KEYS = (imgui.Key.delete, imgui.Key.backspace)     # ⌫ is a Mac's "delete"


def delete_pressed() -> bool:
    """Delete or ⌫ pressed this frame, and nothing else wants it: no text
    field being typed in, no control held, no popup open."""
    return (any(imgui.is_key_pressed(k, False) for k in DELETE_KEYS)
            and not imgui.get_io().want_text_input
            and not imgui.is_any_item_active()
            and not _menu_up())


def _row_on_key(panel, name: str) -> bool:
    """Does the live table have a row on key `name`? Asked only when it is
    pressed. The factory table has none on either of the canvas's two, but
    a row the owner learns onto one is the owner's, and so is one of the
    panel's own (`ui_nav`): the canvas stands down for it."""
    client = ui_client.of(panel)
    rows = client.key_chords() if client is not None else ()
    return (any(n == name.upper() for n, _ in rows)
            or any(n == name for n, _ in ui_nav.key_chords(panel)))


def _bare(key, panel, name: str, shift: bool = False) -> bool:
    """`key` pressed this frame, bare (with SHIFT and nothing else when
    `shift`), and nothing else wants it: no text
    field being typed in, no other modifier held, no control active, no popup
    open, and no row of the live table on `name`."""
    io = imgui.get_io()
    return (imgui.is_key_pressed(key, False)
            and not io.want_text_input
            and not (io.key_ctrl or io.key_super or io.key_alt)
            and bool(io.key_shift) == shift
            and not imgui.is_any_item_active()
            and not imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id)
            and not _row_on_key(panel, name))


def tidy_pressed(panel) -> bool:
    """T pressed this frame, and nothing else wants it (`_bare`)."""
    return _bare(imgui.Key.t, panel, KEY)


def over_canvas(panel, st: dict) -> bool:
    """Is the pointer over the canvas itself: inside the rect the page drew
    it in this frame, and not over the side pane, which lies on it?

    Asked in SCREEN pixels, so only with the editor suspended."""
    px = getattr(panel, "canvas_px", None)
    if px is None or st.get("over_details"):
        return False
    (ox, oy), (w, h) = px[0], px[1]
    m = imgui.get_mouse_pos()
    return ox <= m.x < ox + w and oy <= m.y < oy + h


def add_pressed(panel, st: dict) -> bool:
    """A pressed this frame, nothing else wanting it (`_bare`), with the
    pointer over the canvas (`over_canvas`): the menu opens where the
    pointer is, so a press with the pointer elsewhere is not the
    canvas's."""
    return _bare(imgui.Key.a, panel, ADD_KEY) and over_canvas(panel, st)


def _chord(key) -> bool:
    """⌘ or Ctrl with `key`, pressed this frame, and nothing else wants it:
    no text field being typed in, no control active, no popup open, the
    canvas focused."""
    io = imgui.get_io()
    return (imgui.is_key_pressed(key, False)
            and (io.key_super or io.key_ctrl)
            and not (io.key_alt or io.key_shift)
            and not io.want_text_input
            and not imgui.is_any_item_active()
            and not _menu_up()
            and imgui.is_window_focused())


def _copy_paste(panel, st: dict, view: graphmodel.View) -> None:
    """⌘C / ⌘V on the canvas, for an effect: ⌘C holds the effect instance
    (`st["clip"]`, its name as a value), ⌘V adds a slot to it (``add_node``
    of a ``slot`` of it: the same effect with its knobs on one more picture — unwired until
    a picture is — on the effect's own node), one undo step, and selects
    the effect. Any other selection says what can be copied."""
    copy, paste = _chord(imgui.Key.c), _chord(imgui.Key.v)
    if not (copy or paste):
        return
    if copy:
        sel = _selection(st, view)
        n = sel[1] if sel is not None and sel[0] == "node" else None
        ref = getattr(n, "ref", None)
        if n is None or ref is None or not graphmodel.is_a(ref, "Effect"):
            _note(st, COPY_NOTHING)
            return
        st["clip"] = {"of": ref.effect, "nid": n.id}
        _note(st, None)
        st["said"] = COPIED.format(of=ref.effect)
        return
    clip = st.get("clip")
    if not clip:
        _note(st, PASTE_NOTHING)
        return
    _add_node(panel, "slot", clip["of"]).then(
        lambda a: select_node(panel, clip["of"]) if a[1] is None else None)


def _tidy_key(panel, st: dict) -> None:
    """T asks for the tidy the head's chip asks for (`_place` does it next
    frame); ` asks for the fit a load asks for (`ask_fit`: every node in
    view, in what the pane leaves of the canvas)."""
    if tidy_pressed(panel):
        st["tidy"] = True
    if _bare(imgui.Key.grave_accent, panel, FIT_KEY):
        ask_fit(st)


def _all_key(panel, st: dict, view: graphmodel.View) -> None:
    """C collapses every node and ⇧C expands every node (`expand_all`, as
    the canvas menu's chip does), and the head says which."""
    for on in (False, True):
        if _bare(imgui.Key.c, panel, ALL_KEY, shift=on):
            expand_all(st, view, on)
            st["note"], st["said"] = "", EXPANDED_ALL if on else COLLAPSED_ALL


def _fade_key(panel) -> None:
    """X sends the crossfade the head's fade chip sends."""
    client = ui_client.of(panel)
    if client is not None and _bare(imgui.Key.x, panel, FADE_KEY):
        client.send(Command("crossfade"), label="crossfade")


def _select(st: dict, view: graphmodel.View) -> None:
    """Inside the editor, the nodes drawn: a group Rename… asked for, or a
    frame node `select_node` / `select_id` asked for (OUTPUT's "open on
    GRAPH"), selected and brought on screen. A selection `go_to` asked for
    is a pick, as a click on the canvas is (`canvas_pick`): the pane shows it."""
    if st.pop("deselect", False):
        ed.clear_selection()
    tucked = graphmodel.folded_clusters(view)
    under = [tucked[i] for i in selected_ids(st) if i in tucked]
    if under:                                   # folded over the selection: the interface
        ed.clear_selection()
        ed.select_node(ed.NodeId(_id(st, "n:" + under[0].id)))
    gid = st.pop("select_group", None)          # Rename… (its side pane's name)
    g = view.group(gid) if gid else None
    if g is not None:
        ed.clear_selection()
        ed.select_node(ed.NodeId(_id(st, "n:" + (region_id(g.id) if g.open else g.id))))
        st["canvas_pick"] = st.pop("select_pick", False) or st.get("canvas_pick", False)
        return
    nid = st.pop("select_node", None)
    got = view.node(nid) if nid else None
    cluster = graphmodel.folded_clusters(view).get(got.id) if got is not None else None
    if cluster is not None:
        # an analyzer under a folded interface: unfold it, and select the analyzer
        # once it is drawn (next frame)
        st["open"].add(cluster.id)
        st["select_node"] = nid
        return
    pick = st.pop("select_pick", False)
    if got is not None and not drawn_node(st, got):
        # a member of a folded group: the group is what is drawn, so it is selected
        g = graphmodel.folded(view).get(got.id)
        if g is not None:
            ed.clear_selection()
            ed.select_node(ed.NodeId(_id(st, "n:" + g.id)))
            st["canvas_pick"] = pick or st.get("canvas_pick", False)
            if not st.get("fit"):               # (a go-to frames it itself: `frame_on`)
                ed.navigate_to_selection(False)
        return
    if got is not None:
        ed.clear_selection()
        ed.select_node(ed.NodeId(_id(st, "n:" + got.id)))
        st["canvas_pick"] = pick or st.get("canvas_pick", False)
        if not st.get("fit"):
            ed.navigate_to_selection(False)


def beside_chip(selected: bool, width: float, beside: bool) -> str | None:
    """The head's details chip: shown only while something is
    selected and the page is narrower than `WIDE` (that wide, the details
    sit beside the canvas by themselves), labelled by what a click does."""
    if not selected or width >= WIDE:
        return None
    return "details below" if beside else "details beside"


def head_line(st: dict, view: graphmodel.View) -> str:
    """The head's counts: the nodes drawn (and how many sit idle), the wires drawn
    last frame (a bundle is one), the cables they
    stand for, how many are live."""
    live = sum(1 for c in view.cables if not c.dormant)
    drawn = sum(1 for n in view.nodes if drawn_node(st, n))
    hide = st.get("hide", ())
    idle = sum(1 for n in view.nodes if n.idle and n.id not in hide)
    off = sum(1 for n in view.nodes if n.id in hide)
    nodes = (f"{drawn} nodes" + (f" ({idle} idle)" if idle else "")
             + (f" · {off} hidden" if off else ""))
    return (f"{nodes}  ·  {st['wires']} wires  ·  {len(view.cables)} cables"
            f"  ·  {live} live")


@dataclasses.dataclass(frozen=True)
class Card:
    """One of the head's cards: its `key` (`COLLAPSE` names it), the words
    its bar's hover leads with, Lucide's `icon` for its bar, the width of the
    block drawn on it, that block's draw, which end of the head it sits at,
    and what its bar says of it: lit while `hot`, `words` on the hover."""
    key: str
    title: str
    icon: str
    block_w: float
    draw: Callable
    right: bool = False
    hot: bool = False
    words: str = ""

    @property
    def w(self) -> float:
        return card_w(self.block_w)


def head_short(st: dict, view: graphmodel.View) -> str:
    """`head_line`'s counts in the few words the canvas's card has room
    for: the nodes drawn, the wires, how many cables are live."""
    live = sum(1 for c in view.cables if not c.dormant)
    drawn = sum(1 for n in view.nodes if drawn_node(st, n))
    return f"{drawn} nodes · {st['wires']} wires · {live} live"


def head_cards(panel, st: dict, view: graphmodel.View, selected: bool = False,
               page: float | None = None) -> list[Card]:
    """The head's cards, left to right: the patch's (`_patch_block`) and the
    canvas's (`_canvas_block`) at the left, then at the right the meta
    controller's blocks — the decks' (`ui_decks.block`), the recorder's
    (`ui_record.block`) and the clock's (`ui_tempo.block`); only those
    there is something behind. `page` is the whole page's width, which
    places the details (`beside_chip`)."""
    out = [_patch_card(panel, st),
           Card("canvas", "canvas", "route", CANVAS_W,
                lambda p: _canvas_block(p, st, view, selected, page),
                hot=bool(st["tint"] or st["cost"] or st["note"]), words=head_line(st, view))]
    decks = ui_decks.now(panel)
    if decks is not None:
        yours = next((d for d in decks["decks"] if d["yours"]), None)
        out.append(Card("decks", "decks", "layers", ui_decks.block_w(panel),
                        lambda p: _decks_block(p, st), right=True,
                        hot=bool(yours and yours["on_air"]),
                        words=ui_decks.deck_words(yours["name"], yours["on_air"]) if yours else ""))
    rec = ui_record.now(panel)
    if rec is not None:
        out.append(Card("record", "record", "video", ui_record.BLOCK_W, ui_record.block,
                        right=True, hot=bool(rec["on"]), words=rec["line"]))
    t = ui_tempo.now(panel) if ui_tempo.shown(panel) else None
    if t is not None:
        out.append(Card("tempo", "tempo", "activity", ui_tempo.BLOCK_W, ui_tempo.block,
                        right=True, hot=bool(t["on_beat"]), words=f"{t['bpm']:.1f} BPM"))
    return out


def card_w(block: float) -> float:
    """The card a block `block` px wide is drawn on, `CARD_PAD` around it."""
    return block + 2 * CARD_PAD


def card_h() -> float:
    """Every card's height: a block (`ui_tempo.BLOCK_H`), the row under it —
    a link's or a line's, or a fader's frame where that is taller — and
    `CARD_PAD` around them."""
    return ui_tempo.BLOCK_H + ui_tempo.LINK_GAP + foot_h() + 2 * CARD_PAD


def foot_h() -> float:
    """The row under a card's block."""
    return max(ui_tempo.LINK_H, imgui.get_frame_height())


def blocks_w(widths) -> float:
    """`widths` side by side, `TEMPO_GAP` between."""
    widths = list(widths)
    return sum(widths) + TEMPO_GAP * max(len(widths) - 1, 0)


def head_bars(width: float, cards: list[tuple[str, float]]) -> set[str]:
    """Which of the head's cards are drawn as bars on a head `width` px
    wide: `cards` is each card's key and its width, whole. None while they
    all fit side by side; else they give way one at a time in `COLLAPSE`'s
    order, each to a `BAR_W` bar, until what is left fits — so a card is
    whole or a bar, never squeezed and never under the side pane. Every
    card a bar is the least the head asks for."""
    out: set[str] = set()
    keys = {k for k, _w in cards}
    for key in (None, *COLLAPSE):
        if key in keys:
            out.add(key)
        if blocks_w(BAR_W if k in out else w for k, w in cards) <= width + 0.5:
            break
    return out


def _card(w: float, draw: Callable, panel, block: float | None = None) -> None:
    """One block on its card from the cursor: the card's ground and border,
    `w` × `card_h`, then `draw(panel)` inset by `CARD_PAD` — or, on a card
    wider than its block needs (the rail's, all one width), `block` px of it
    in the card's middle."""
    pos, h = imgui.get_cursor_screen_pos(), card_h()
    dl = imgui.get_window_draw_list()
    hi = imgui.ImVec2(pos.x + w, pos.y + h)
    dl.add_rect_filled(pos, hi, ui.u32(CARD_FILL), CARD_ROUND)
    dl.add_rect(pos, hi, ui.u32(ui.LINE), CARD_ROUND, 1.0)
    inset = CARD_PAD if block is None else float(round((w - block) / 2))
    imgui.begin_group()
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(0.0, 0.0))
    imgui.dummy(imgui.ImVec2(w, CARD_PAD))
    imgui.pop_style_var()
    imgui.indent(inset)
    draw(panel)
    imgui.unindent(inset)
    imgui.set_cursor_screen_pos(pos)
    imgui.dummy(imgui.ImVec2(w, h))
    imgui.end_group()


def bar_id(key: str) -> str:
    """The imgui id of card `key`'s bar."""
    return f"graph.card.{key}"


def _bar(card: Card, panel, size: tuple[float, float] | None = None,
         beside: bool = False) -> None:
    """`card` as a bar from the cursor, `size` px (None: `BAR_W` × `card_h`,
    the head's): its icon at its top-left end, and a mark down the rest of
    its length, red while the card is `hot` (the deck edited, the recorder
    running, the beat). Its hover says which card it is and the card's
    `words`; a click opens the whole card in a popup, kept inside the
    window — under the bar, or at its right when `beside` (the rail's)."""
    pos = imgui.get_cursor_screen_pos()
    w, h = size if size is not None else (BAR_W, card_h())
    hit = imgui.invisible_button(f"{card.title}##{bar_id(card.key)}", imgui.ImVec2(w, h))
    over = imgui.is_item_hovered()
    popup = f"##{bar_id(card.key)}.popup"
    up = imgui.is_popup_open(popup)
    dl = imgui.get_window_draw_list()
    hi = imgui.ImVec2(pos.x + w, pos.y + h)
    dl.add_rect_filled(pos, hi, ui.u32(CARD_FILL), CARD_ROUND)
    dl.add_rect(pos, hi, ui.u32(ui_block.HOT_EDGE if over or up else ui.LINE), CARD_ROUND, 1.0)
    across = w > h                              # lying along a row: its mark runs sideways
    end = min(w, h)
    cx, cy = pos.x + end / 2, pos.y + end / 2   # the icon's square, at the top-left end
    ink = ui.TEXT if over or up else ui.DIM
    if ui_kit.ready():
        ui_kit.mod("draw").icon_centred(dl, card.icon, cx, cy, BAR_ICON,
                                        (ink.x, ink.y, ink.z, ink.w))
    else:
        imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
        letter = card.title[:1].upper()
        size_ = imgui.calc_text_size(letter)
        dl.add_text(imgui.ImVec2(cx - size_.x / 2, cy - size_.y / 2), ui.u32(ink), letter)
        imgui.pop_font()
    mark = ui.u32(ui.RED if card.hot else ui_block.ACCENT)
    if across:
        dl.add_rect_filled(imgui.ImVec2(pos.x + end, cy - BAR_MARK / 2),
                           imgui.ImVec2(hi.x - CARD_PAD, cy + BAR_MARK / 2), mark, BAR_MARK / 2)
    elif h - end > 2 * CARD_PAD:
        dl.add_rect_filled(imgui.ImVec2(cx - BAR_MARK / 2, pos.y + end),
                           imgui.ImVec2(cx + BAR_MARK / 2, hi.y - CARD_PAD), mark, BAR_MARK / 2)
    if over and not up:
        ui.tooltip(" — ".join(x for x in (card.title, card.words) if x) + f"\n\n{BAR_TIP}")
    if hit:
        imgui.open_popup(popup)
    if not (hit or up):
        return
    display = imgui.get_io().display_size
    tall = card_h() + 2 * CARD_PAD
    if beside:
        at = imgui.ImVec2(hi.x + 4, max(min(pos.y, display.y - tall - BAR_EDGE), 0.0))
    else:
        at = imgui.ImVec2(max(min(pos.x, display.x - card.w - BAR_EDGE), 0.0), hi.y + 4)
    imgui.set_next_window_pos(at)
    imgui.set_next_window_size(imgui.ImVec2(card.w, 0.0))
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(CARD_PAD, CARD_PAD))
    imgui.push_style_var(imgui.StyleVar_.popup_rounding, CARD_ROUND)
    imgui.push_style_color(imgui.Col_.popup_bg, CARD_FILL)
    if imgui.begin_popup(popup):
        card.draw(panel)
        imgui.end_popup()
    imgui.pop_style_color()
    imgui.pop_style_var(2)


def _slide(st: dict, key: str, on: bool, dt: float) -> float:
    """How far open a surface is this frame, 0 shut … 1 open: `st[key]`
    drawn toward `on` by a critically damped spring (`SLIDE_RATE`), which
    starts fast, never overshoots, and keeps its speed (`st[key + "_v"]`)
    through a change of mind, so a slide turned back mid-way bends round
    rather than jumping. A surface first seen is where it is to be."""
    goal = 1.0 if on else 0.0
    x = st.get(key)
    if x is None:
        x, v = goal, 0.0
    else:
        v, w, dt = st.get(key + "_v", 0.0), SLIDE_RATE, max(dt, 0.0)
        d, decay = x - goal, math.exp(-w * dt)
        pull = v + w * d
        x, v = goal + (d + pull * dt) * decay, (v - w * pull * dt) * decay
        if abs(x - goal) < SLIDE_NEAR and abs(v) < SLIDE_NEAR * w:
            x, v = goal, 0.0
    st[key], st[key + "_v"] = x, v
    return min(max(x, 0.0), 1.0)


def rail_width(cards: list[Card], up: bool) -> float:
    """The rail's width: its widest card and `RAIL_PAD` each side while it
    is `up`; shut, a bar's."""
    inner = max((c.w for c in cards), default=BAR_W) if up else BAR_W
    return inner + 2 * RAIL_PAD


def _rail(panel, st: dict, cards: list[Card], pos: tuple[float, float],
          size: tuple[float, float], up: bool, open_w: float) -> None:
    """The rail: the page's left column, its whole height, the cards
    (`head_cards`) stacked down it (`ui.rail` shuts and opens it: the top
    bar's button, `_top_bar`). Open, each card is whole and as wide
    as the widest; the cards a page that short has no room for are bars
    lying across the rail (`head_bars`, by height). Shut, the rail is a
    bar wide and every card is a bar. A bar opens its card at the rail's
    right. It is laid out as it is going to be from the moment it is asked:
    sliding shut it is already its bars, at its left edge, and sliding open
    its cards, `open_w` inside its padding, which `size` clips. `st["head_bars"]` is the keys
    drawn as bars."""
    # its first card's top is the canvas's: the child starts `RAIL_LIFT` over
    # it and pads that much, so its clip keeps the card's top border
    pos, size = (pos[0], pos[1] - RAIL_LIFT), (size[0], size[1] + RAIL_LIFT)
    imgui.set_cursor_screen_pos(imgui.ImVec2(*pos))
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(RAIL_PAD, RAIL_LIFT))
    imgui.push_style_color(imgui.Col_.child_bg, imgui.ImVec4(0, 0, 0, 0))
    imgui.push_style_color(imgui.Col_.border, imgui.ImVec4(0, 0, 0, 0))
    flags = imgui.WindowFlags_.no_scrollbar | imgui.WindowFlags_.no_scroll_with_mouse
    if imgui.begin_child("##graph.rail", imgui.ImVec2(*size), imgui.ChildFlags_.borders, flags):
        imgui.pop_style_color()
        inner = open_w if up else size[0] - 2 * RAIL_PAD
        room = imgui.get_content_region_avail().y
        if up:
            bars = head_bars(room, [(c.key, card_h()) for c in cards])
        else:
            bars = {c.key for c in cards}
        st["head_bars"] = bars
        x, y = imgui.get_cursor_pos_x(), imgui.get_cursor_pos_y()
        for card in cards:
            imgui.set_cursor_pos(imgui.ImVec2(x, y))
            if card.key not in bars:
                _card(inner, card.draw, panel, card.block_w)
                y += card_h() + TEMPO_GAP
            elif up:
                _bar(card, panel, (inner, BAR_W), beside=True)
                y += BAR_W + TEMPO_GAP
            else:
                _bar(card, panel, (BAR_W, RAIL_BAR_H), beside=True)
                y += RAIL_BAR_H + TEMPO_GAP
    else:
        imgui.pop_style_color()
    imgui.end_child()
    imgui.pop_style_color()
    imgui.pop_style_var()


def loaded_name(panel) -> tuple[str | None, bool]:
    """The loaded patch's name, None with none, and whether the deck has
    moved off it."""
    said = ui_loadable._loaded(panel) if ui_client.of(panel) is not None else None
    name = said["current"] if said is not None else None
    return name, bool(name) and ui_loadable.deck_edited(panel)


def _top_bar(panel, wide: bool, up: bool, rail_up: bool, graph_x: float) -> None:
    """The page's top bar, `TOP_H` tall and the page's whole width: the
    rail's shut / open button at its left (a wide page: a narrow one has no
    rail), the loaded patch's name — its left edge the canvas surface's,
    `graph_x` from the bar's left, the canvas's edge beside the shut
    rail: it stays there whatever the rail does; a red dot
    after it while the deck has moved off it — then what the panel says
    (`ui.Panel.status_line`), and the side pane's button at its right, the
    two buttons the same but for the side their icon marks. A click flips
    ``ui.rail`` / ``ui.side``, as their keys do. Lucide's panel icons on the
    kit; arrows off it. The cursor is left under the bar."""
    at = imgui.get_cursor_screen_pos()
    width = imgui.get_content_region_avail().x
    pad = imgui.get_style().window_padding.x
    y = at.y + (TOP_H - TOGGLE) / 2
    kit = ui_kit.ready()
    k = ui_kit.begin(panel) if kit else None

    def toggle(cid: str, x: float, icon: str, on: bool, tips, target: str, way) -> None:
        if kit:
            with ui_kit.mod("uictx").chrome(k):
                got = ui_kit.mod("interact").icon_button(k, cid, x, y, TOGGLE, icon)
            hit, over = got.clicked, got.hovered
        else:
            imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
            hit = imgui.arrow_button(f"##{cid}", way[0 if on else 1])
            over = imgui.is_item_hovered()
        if over:
            ui.tooltip(tips[0 if on else 1])
        if hit:
            ui_nav.put(panel, target, not on)

    # each button's middle is the shut rail's: over its column of bars
    inset = (BAR_W + 2 * RAIL_PAD - TOGGLE) / 2
    x = at.x + inset
    if wide:
        toggle(RAIL_ID, x, RAIL_ICON, rail_up, RAIL_TIP, "ui.rail",
               (imgui.Dir.left, imgui.Dir.right))
        x += TOGGLE + inset
    x = max(x, at.x + graph_x)
    right = at.x + width - inset - TOGGLE
    toggle(TOGGLE_ID, right, TOGGLE_ICON, up, TOGGLE_TIP, "ui.side",
           (imgui.Dir.right, imgui.Dir.left))
    name, edited = loaded_name(panel)
    # the name has `NAME_SHARE` of the bar at most, so on a narrow page there
    # is still a line for what the panel says
    room = right - pad - x
    most = room * NAME_SHARE - (2 * ui.DOT_R + pad if edited else 0.0)
    if most > 0.0:
        ink = ui.TEXT if name else ui.DIM
        if kit:
            with ui_kit.mod("uictx").chrome(k):
                w = ui_kit.mod("draw").label(
                    k.dl, x, at.y, name or NO_PATCH, k.faces, "semibold", TOP_NAME_SIZE,
                    (ink.x, ink.y, ink.z, ink.w), baseline_box=TOP_H, max_w=most)
        else:
            words = ui.fit_text(name or NO_PATCH, most)
            imgui.set_cursor_screen_pos(
                imgui.ImVec2(x, at.y + (TOP_H - imgui.get_text_line_height()) / 2))
            imgui.text_colored(ink, words)
            w = imgui.calc_text_size(words).x
        if edited:
            imgui.get_window_draw_list().add_circle_filled(
                imgui.ImVec2(x + w + pad, at.y + TOP_H / 2), ui.DOT_R,
                imgui.get_color_u32(ui.RED))
            w += pad + ui.DOT_R
        if name and imgui.is_window_hovered() and imgui.is_mouse_hovering_rect(
                imgui.ImVec2(x, at.y), imgui.ImVec2(x + w, at.y + TOP_H)):
            ui.tooltip(f"the loaded patch — {name}{', edited' if edited else ''}")
        x += w + 2 * pad
        if right - pad - x > 0.0:
            imgui.set_cursor_screen_pos(imgui.ImVec2(x, at.y))
            panel.status_line(right - pad - x, TOP_H)
    # (an item, so the flow knows the bar's height: the next one starts `TOP_H` down)
    imgui.set_cursor_screen_pos(
        imgui.ImVec2(at.x, at.y + TOP_H - imgui.get_style().item_spacing.y))
    imgui.dummy(imgui.ImVec2(width, 0.0))


def _head(panel, st: dict, cards: list[Card]) -> None:
    """The head: the cards as one row `card_h` tall along the page's top,
    where the page is too narrow for the rail beside the canvas — the
    patch's and the canvas's from its left, the meta controller's flush
    right. The cards a head that narrow has no room for are bars
    (`head_bars`, `_bar`). `st["head_bars"]` is the keys drawn as bars."""
    width = imgui.get_content_region_avail().x
    flags = (imgui.WindowFlags_.no_scrollbar | imgui.WindowFlags_.no_scroll_with_mouse
             | imgui.WindowFlags_.no_background)
    if imgui.begin_child("##graph.head", imgui.ImVec2(width, card_h()), 0, flags):
        bars = st["head_bars"] = head_bars(width, [(c.key, c.w) for c in cards])
        x0 = imgui.get_cursor_pos_x()
        at = x0
        flush = width - blocks_w(BAR_W if c.key in bars else c.w for c in cards if c.right)
        for i, card in enumerate(cards):
            if card.right and not (i and cards[i - 1].right):
                at = max(at, x0 + flush)
            if i:
                imgui.same_line()
            imgui.set_cursor_pos_x(at)
            if card.key in bars:
                _bar(card, panel)
                at += BAR_W + TEMPO_GAP
            else:
                _card(card.w, card.draw, panel)
                at += card.w + TEMPO_GAP
    imgui.end_child()


def _row(o: imgui.ImVec2, y: float) -> None:
    """The cursor to `y` px under a block's top-left `o`."""
    imgui.set_cursor_screen_pos(imgui.ImVec2(o.x, o.y + y))


def _block_title(o: imgui.ImVec2, title: str) -> None:
    """A block's title in its top-left corner, in the label face."""
    _row(o, 0.0)
    ui._micro(title)


def _chip_h() -> float:
    return imgui.get_text_line_height() + 2 * ui.CHIP_PAD.y


def _patch_card(panel, st: dict) -> Card:
    """The patch's card: lit while the deck has moved off its patch, its
    words the patch's name."""
    said = ui_loadable._loaded(panel)
    name = said["current"] if said is not None else None
    edited = ui_loadable.deck_edited(panel)
    words = (name or NO_PATCH) + (" · edited" if edited else "")
    return Card("patch", "patch", "save", PATCH_W, lambda p: _patch_block(p, st),
                hot=edited, words=words)


def _patch_block(panel, st: dict) -> None:
    """The patch's block, `PATCH_W` × a card's inside. The block itself is
    saving (`ui_loadable.save_block`): the **save** pad, which is the loaded
    patch's name and lights while the deck has moved off it, and down its
    right the ways to a new file — save as, save to, duplicate. On the row
    under it, what puts another patch on the deck: **open** (one from the
    library, off air, ui_browse), **new** (a blank one) and **playlist** (its
    controls in a popup, ui_playlist). With no meta controller (a panel from
    a test), the playlist's chip alone."""
    o = imgui.get_cursor_screen_pos()
    imgui.begin_group()
    client = ui_client.of(panel)
    if client is None or client.decks() is None:
        _block_title(o, "PATCH")
        _row(o, ui_tempo.BLOCK_H - _chip_h())
        ui_playlist.chip(panel, st)
    else:
        _row(o, 0.0)
        ui_loadable.save_block(panel, PATCH_W)
        _row(o, ui_tempo.BLOCK_H + ui_tempo.LINK_GAP)
        ui_browse.chip(panel)               # onto the deck off air: the meta controller's
        if ui_loadable.new_w(panel) > 0:
            imgui.same_line()
            ui_loadable.new_chip(panel)
        if (words := ui_playlist.label(panel)) is not None:
            imgui.same_line()
            fits = ui.chip_w(words) <= o.x + PATCH_W - imgui.get_cursor_screen_pos().x
            ui_playlist.chip(panel, st, None if fits else ui_playlist.SHORT)
    _row(o, 0.0)
    imgui.dummy(imgui.ImVec2(PATCH_W, ui_tempo.BLOCK_H + ui_tempo.LINK_GAP + foot_h()))
    imgui.end_group()


def _canvas_block(panel, st: dict, view: graphmodel.View, selected: bool = False,
                  page: float | None = None) -> None:
    """The canvas's block, `CANVAS_W` × a card's inside: **Turbo Tidy** and
    **patches** (the browser), the **canvas** menu under them, and on the
    row under those what the canvas holds (`head_short`, or the frame's cost
    while that mark is lit), cut to fit and whole on its hover — or, on a
    page too narrow for the pane beside the canvas, the chip that puts it
    there (`beside_chip`)."""
    o = imgui.get_cursor_screen_pos()
    imgui.begin_group()
    _block_title(o, "CANVAS")
    _row(o, PATCH_NAME_Y)
    _tidy_chip(st)
    imgui.same_line()
    _patches_chip(panel)
    # its words change with its toggles: on a row of its own, so nothing
    # beside it moves under the hand
    _row(o, ui_tempo.BLOCK_H - _chip_h())
    words = canvas_words(st)
    if ui.chip_w(words) > CANVAS_W:         # how many, its hover says which
        words = f"canvas: {len(canvas_on(st))} on"
    _canvas_menu(panel, st, view, words)
    _row(o, ui_tempo.BLOCK_H + ui_tempo.LINK_GAP)
    label = beside_chip(selected, imgui.get_content_region_avail().x if page is None else page,
                        st["beside"])
    if label is not None:
        if ui.chip(f"{label}##graph"):
            st["beside"] = not st["beside"]
        if imgui.is_item_hovered():
            ui.tooltip(BESIDE_TIP)
    else:
        whole = st.get("cost_line", "") if st["cost"] else head_line(st, view)
        line = whole if st["cost"] else head_short(st, view)
        imgui.set_cursor_pos_y(imgui.get_cursor_pos_y() + (foot_h() - ui.FONT_MICRO) / 2)
        imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
        cut = ui.fit_text(line, CANVAS_W)
        imgui.pop_font()
        ui._micro(cut)
        if imgui.is_item_hovered():
            ui.tooltip(f"{whole}\n\n{EDIT_HINT}")
    _row(o, 0.0)
    imgui.dummy(imgui.ImVec2(CANVAS_W, ui_tempo.BLOCK_H + ui_tempo.LINK_GAP + foot_h()))
    imgui.end_group()


def says(panel) -> tuple[str, str]:
    """What the page has to say, for the status line's message slot
    (`ui.Panel._message`): its warning (`st["note"]`: why the last edit was
    refused, standing until the next edit) and the last edit's words
    (`st["said"]`)."""
    st = _state(panel)
    return st["note"] or "", st["said"] or ""


def _tidy_chip(st: dict) -> None:
    """**Turbo Tidy** and its flames."""
    if ui.chip(TIDY_CHIP):
        st["tidy"] = True
        flames(st).burst = FLAME_BURST
    hot = imgui.is_item_hovered()
    if hot:
        ui.tooltip(TIDY_TIP)
    flames(st).step(imgui.get_item_rect_min(), imgui.get_item_rect_max(), hot,
                    imgui.get_io().delta_time)
    flames(st).draw(imgui.get_window_draw_list())


def _drop_menu(popup: str, clicked: bool, tip: str) -> bool:
    """The head's chip just drawn as a menu: `clicked` opens `popup` under it,
    `tip` its hover while that is shut. True while the popup is open and
    begun: the caller draws it and ends it. Shut, nothing is built."""
    if clicked:
        imgui.open_popup(popup)
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        imgui.set_next_window_pos(imgui.ImVec2(lo.x, hi.y + 4))
    elif imgui.is_item_hovered():
        ui.tooltip(tip)
    return imgui.begin_popup(popup)


def canvas_on(st: dict) -> list[str]:
    """The canvas's toggles that are on, by their words, in the menu's order."""
    return [words for key, words in CANVAS_TOGGLES if st[key]]


def canvas_words(st: dict) -> str:
    """The canvas menu's chip: what is on, so a filter or a mark is read
    without opening it — "canvas: patch only · tint"; the bare word
    with nothing on."""
    on = canvas_on(st)
    return "canvas" + (": " + " · ".join(on) if on else "")


def _canvas_menu(panel, st: dict, view: graphmodel.View, words: str) -> None:
    """The **canvas** chip and its menu: what the canvas draws (expand all,
    the filter, tint cables, gpu cost) and
    the counts. Lit while a mark is on it (tint, gpu cost): those two are off
    by default and change every cable or node. The menu stays open through
    its clicks."""
    hit = ui.lit_chip(f"{words}##graph.canvas", st["tint"] or st["cost"])
    full = canvas_words(st)
    if not _drop_menu(CANVAS_POPUP, hit, CANVAS_TIP if words == full else f"{full}\n{CANVAS_TIP}"):
        return
    any_open = bool(st["open"])
    if ui.chip("collapse all##graph" if any_open else "expand all##graph"):
        expand_all(st, view, not any_open)
    if imgui.is_item_hovered():
        ui.tooltip(ALL_TIP)
    if ui.chip_group(["patch only##graph"], [st["patch_only"]], [PATCH_ONLY_TIP]) == 0:
        st["patch_only"] = not st["patch_only"]
    _tint_chip(st)
    _cost_chip(st)
    hit = ui.chip_group([f"{w}##graph.wires" for w in WIRE_STYLES],
                        [w == st["wire_style"] for w in WIRE_STYLES],
                        [WIRES_TIP] * len(WIRE_STYLES))
    if hit is not None:
        st["wire_style"] = WIRE_STYLES[hit]
    if ui.lit_chip("dim others##graph.wires", st["wire_dim"]):
        st["wire_dim"] = not st["wire_dim"]
    if imgui.is_item_hovered():
        ui.tooltip(WIRE_DIM_TIP)
    imgui.text_disabled(head_line(st, view))
    if imgui.is_item_hovered():
        ui.tooltip(EDIT_HINT)
    imgui.end_popup()


NOTHING_WANTED = {"chip": None, "lines": [], "windows": []}


def panel_wants(panel, fresh: bool = False) -> dict:
    """What the loaded patch wants that this Mac lacks, as the panel's
    client reads it once a frame (`ui_client.PanelClient.wants`; `fresh`: now):
    the devices missing (``chip``, ``lines``) and the output windows nothing
    shows (``windows``). The status line, the PRESET strip and OUTPUT share it;
    nothing wanted with no client (a panel from a test)."""
    client = ui_client.of(panel)
    return client.wants(fresh) if client is not None else NOTHING_WANTED


def window_wants(panel) -> list[str]:
    """The windows the loaded patch wires or cuts that this Mac has
    not open, one line each (`panel_wants`, read now) — what OUTPUT and the
    status line say; [] with no loadable patches (a test's panel)."""
    return list(panel_wants(panel, fresh=True)["windows"])


def panel_off_air(panel) -> bool:
    """Is the panel on the deck off air (`ui_client.PanelClient.decks`)? False
    with no meta controller (a panel from a test)."""
    client = ui_client.of(panel)
    decks = client.decks() if client is not None else None
    return decks is not None and any(d["yours"] and not d["on_air"] for d in decks["decks"])


def _decks_block(panel, st: dict) -> None:
    """The decks' block (`ui_decks.block`). A click on the other deck's tile
    moves the panel at the page's end (`_arrive`): this frame's view and
    selection are of the deck it is on."""
    ui_decks.block(panel, lambda n: st.__setitem__("panel_to", n))


def _arrive(panel, st: dict) -> None:
    """The page is drawn: the panel goes to the deck its tile was clicked for
    (`st["panel_to"]`, its number; `go_deck`)."""
    to = st.pop("panel_to", None)
    if to is not None:
        go_deck(panel, to)


def go_deck(panel, to: int) -> None:
    """The panel to deck `to` (1 or 2), by the client's ``point``, landing for
    the next frame: a tile's click at the page's end (`_arrive`) and the
    panel's deck keys (`ui_nav`). A name being typed is dropped on the way —
    the field commits to whatever deck the panel is on when it is answered,
    and the name was begun for the one being left
    (`ui_loadable.cancel_naming`)."""
    client = ui_client.of(panel)
    if client is None:
        return
    ui_loadable.cancel_naming(panel)
    put_down(panel, _state(panel))          # a node in hand stays on the deck it was made on
    client.send(Command("point", str(to)), label=f"to deck {to}")


def _tint_chip(st: dict) -> None:
    """The canvas menu's **pictures · tint cables** chip: off by
    default; lit, the picture cables are tinted (`tint`)."""
    if ui.lit_chip(TINT_LABEL, st["tint"]):
        st["tint"] = not st["tint"]
    if imgui.is_item_hovered():
        ui.tooltip(TINT_TIP)


# ---------------------------------------------------------------- gpu cost at a glance

def _cost_chip(st: dict) -> None:
    """The canvas menu's **gpu cost** chip, its last: off by default;
    lit, every render node is marked by its GPU time (`_costs`, `_cost_style`,
    `_cost_badge`)."""
    if ui.lit_chip(COST_LABEL, st["cost"]):
        st["cost"] = not st["cost"]
    if imgui.is_item_hovered():
        ui.tooltip(COST_TIP)


def ease_costs(prev: dict[str, float], ms: dict[str, float], ran, dt: float,
               tau: float = COST_TAU) -> dict[str, float]:
    """Each node's time, eased: `prev` (last frame's, ms) moved
    toward this frame's median `ms` by 1 − e^(−dt/tau), so a mark settles in
    about `tau` seconds whatever the frame rate and a ranking does not flicker
    between two nodes of nearly one cost. A node new to the timer starts at its
    time (not from 0, which would rank it cheap for a second). A node not in
    `ran` (this frame's `gpu_ran`; None, not yet known: every node counts) made
    nothing this frame and drops out — it is not a node of no cost."""
    k = 1.0 - math.exp(-dt / tau) if tau > 0 and dt > 0 else (1.0 if tau <= 0 else 0.0)
    out: dict[str, float] = {}
    for name, v in ms.items():
        if ran is not None and name not in ran:
            continue
        old = prev.get(name)
        out[name] = float(v) if old is None else old + (float(v) - old) * k
    return out


def fold_owners(ms: dict[str, float], owner: dict[str, str]) -> dict[str, float]:
    """Each pass timed under a name no canvas node carries added to the node
    it belongs to (`owner`, the frame's `gpu_owner`): a delay's
    write to its delay, a look-back's capture to its look-back — so the
    canvas card's line never names a pass no badge shows."""
    out: dict[str, float] = {}
    for name, v in ms.items():
        key = owner.get(name, name)
        out[key] = out.get(key, 0.0) + float(v)
    return out


def rank_costs(ms: dict[str, float]) -> dict[str, tuple[int, float]]:
    """Node → (rank, heat) within the frame: rank 1 the costliest
    (ties by name, so a tie never swaps), heat its time over the costliest's
    (0…1: the costliest is 1, a node of no time 0; every 0 with nothing
    costing)."""
    order = sorted(ms.items(), key=lambda kv: (-kv[1], kv[0]))
    top = order[0][1] if order else 0.0
    return {name: (i + 1, (v / top) if top > 0 else 0.0) for i, (name, v) in enumerate(order)}


def heat_rgb(k: float) -> tuple[float, float, float]:
    """A heat 0…1 as a colour on a hot ramp: black, through deep
    red, orange and yellow, to white — every step brighter than the last, so
    it reads as black-to-white for someone who cannot tell red from green."""
    k = max(0.0, min(1.0, float(k)))
    return (min(1.0, 3.0 * k), max(0.0, min(1.0, 3.0 * k - 1.0)), max(0.0, min(1.0, 3.0 * k - 2.0)))


def cost_line(ms: dict[str, float], labels: dict[str, str], note: str = "",
              top: int = COST_TOP) -> str:
    """The canvas card's line while the chip is lit: the frame's total GPU
    time over its timed nodes and its `top` costliest by label, as
    "gpu 4.20 ms in nodes · Blocks 2.10 · Bloom 0.90 · scene 0.60"; the
    timer's `note` when it has no times (a context with no timer queries)."""
    if not ms:
        return f"gpu: {note}" if note else "gpu: measuring…"
    ranked = sorted(ms.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    names = "  ·  ".join(f"{labels.get(n, n)} {v:.2f}" for n, v in ranked)
    return f"gpu {sum(ms.values()):.2f} ms in nodes  ·  {names}"


@dataclasses.dataclass(frozen=True)
class Cost:
    """A render node's mark this frame: its eased time (`ms`, None
    when it made nothing this frame), its `rank` (1 the costliest, 0 for
    nothing) and its `heat` (0…1, its share of the costliest's time)."""

    ms: float | None
    rank: int = 0
    heat: float = 0.0

    @property
    def words(self) -> str:
        if self.ms is None:
            return COST_NOTHING
        head = f"#{self.rank} · " if 0 < self.rank <= COST_TOP else ""
        return f"{head}{self.ms:.2f} ms"


NOTHING = Cost(None)


def node_cost(st: dict, n: graphmodel.VNode) -> Cost | None:
    """Canvas node `n`'s gpu cost mark, or None for none: the chip
    off, a node that is not the frame's (the modulation side), one with no
    pass of its own (`gpu_free`: its time is its consumer's), one the frame
    has not reported on yet. A node with a time is its `Cost`; a render node
    the frame did not build (faint, unreached) or built but ran nothing for
    (an effect switched off, a branch behind a switch's unpicked input) is
    `NOTHING`."""
    if not st.get("cost") or n.kind not in graphmodel.FRAME_VKINDS:
        return None
    name = thumb_name(n)
    got = st.get("cost_rank", {}).get(name)
    if got is not None:
        return Cost(st["cost_ms"][name], *got)
    made = st.get("cost_made")
    if made is None:
        return None
    if name not in made["gpu_built"]:
        return NOTHING if n.faint else None
    if name in made["gpu_ran"] or name in made["gpu_free"]:
        return None                     # (ran: its median not read back yet)
    return NOTHING


def _costs(panel, st: dict, view: graphmodel.View, dt: float) -> None:
    """Once a frame: the renderer's GPU medians as the client reads them
    (`ui_client.PanelClient.costs`), for a thumbnail's hover (`st["gpu_ms"]`);
    while the chip is lit, the client asks the renderer to say what each node
    made (``watch``) and the medians are eased and ranked (`ease_costs`,
    `rank_costs`), with the canvas card's line; off, forgotten — nothing asked,
    nothing eased, nothing drawn."""
    client = ui_client.of(panel)
    got = client.costs(watch=bool(st["cost"])) if client is not None else None
    st["gpu_ms"] = got["ms"] if got is not None else {}
    if not st["cost"]:
        if st["cost_ms"] or "cost_made" in st:
            st["cost_ms"] = {}
            for k in ("cost_rank", "cost_made", "cost_line", "cost_of"):
                st.pop(k, None)
        return
    deck = view.landing[0]
    if st.get("cost_of") != deck:           # another deck's renderer: its own history
        st["cost_of"], st["cost_ms"] = deck, {}
    made = got["made"] if got is not None else None
    st["cost_made"] = made
    ms = fold_owners(got["ms"], got["owner"]) if got is not None else {}
    st["cost_ms"] = ease_costs(st["cost_ms"], ms,
                               made["gpu_ran"] if made is not None else None, dt)
    st["cost_rank"] = rank_costs(st["cost_ms"])
    labels = {thumb_name(n): n.label for n in view.nodes if n.kind in graphmodel.FRAME_VKINDS}
    st["cost_line"] = cost_line(st["cost_ms"], labels, got["note"] if got is not None else "")


@contextmanager
def _cost_style(st: dict, n: graphmodel.VNode):
    """Node `n` drawn with its gpu cost: its ground leant up the
    hot ramp by its heat (at most `COST_FILL` of the way, so its words stay
    legible) and its border the ramp's colour, wider the costlier; a node
    that made nothing a thin grey border. Nothing pushed with the chip off."""
    c = node_cost(st, n)
    if c is None:
        yield
        return
    if c.ms is None:
        ed.push_style_color(ed.StyleColor.node_border, COST_FAINT)
        ed.push_style_var(ed.StyleVar.node_border_width, COST_BORDER[0])
        try:
            yield
        finally:
            ed.pop_style_var()
            ed.pop_style_color()
        return
    bg = ed.get_style().color_(ed.StyleColor.node_bg)
    hot = heat_rgb(c.heat * COST_FILL)
    k = c.heat
    ground = imgui.ImVec4(bg.x + (hot[0] - bg.x) * k, bg.y + (hot[1] - bg.y) * k,
                          bg.z + (hot[2] - bg.z) * k, max(bg.w, 0.9))
    ed.push_style_color(ed.StyleColor.node_bg, ground)
    ed.push_style_color(ed.StyleColor.node_border, imgui.ImVec4(*heat_rgb(max(c.heat, 0.15)), 1.0))
    ed.push_style_var(ed.StyleVar.node_border_width,
                      COST_BORDER[0] + (COST_BORDER[1] - COST_BORDER[0]) * c.heat)
    try:
        yield
    finally:
        ed.pop_style_var()
        ed.pop_style_color(2)


COST_BADGE_PAD = 6.0        # a badge's words from its ends (canvas units)


def cost_badge_rect(node_pos: tuple[float, float], node_w: float,
                    text: tuple[float, float]) -> tuple[tuple[float, float], tuple[float, float]]:
    """A gpu cost badge's corners (top left, bottom right) for a node at
    `node_pos` `node_w` wide, its words `text` (w, h) in size: right-aligned
    8 units in from the node's right end, its bottom edge on the node's top
    edge. The node editor draws its nodes over the canvas's draw list, so
    any part of the pill below that edge is hidden behind the node."""
    h = max(COST_BADGE_H, text[1] + 4)
    w = text[0] + 2 * COST_BADGE_PAD
    x1 = node_pos[0] + max(node_w, NODE_W) - 8.0
    y1 = node_pos[1]
    return (x1 - w, y1 - h), (x1, y1)


def _cost_badge(st: dict, n: graphmodel.VNode) -> None:
    """Node `n`'s gpu cost badge, just drawn: its time ("#1 ·
    2.10 ms") or "made nothing" on a small pill sitting on its top edge,
    right-aligned, on the canvas's draw list — over the node, never in its
    layout, so lighting the chip moves nothing."""
    c = node_cost(st, n)
    if c is None:
        return
    k = ed.NodeId(_id(st, "n:" + n.id))
    p, sz = ed.get_node_position(k), ed.get_node_size(k)
    words = c.words
    size = imgui.calc_text_size(words)
    pad = COST_BADGE_PAD
    (ax, ay), (bx, by) = cost_badge_rect((p.x, p.y), float(sz.x), (size.x, size.y))
    a, b = imgui.ImVec2(ax, ay), imgui.ImVec2(bx, by)
    h = by - ay
    if c.ms is None:
        ground, ink = imgui.ImVec4(0.12, 0.12, 0.13, 0.95), COST_FAINT
    else:
        rgb = heat_rgb(max(c.heat, 0.15))
        ground = imgui.ImVec4(*rgb, 1.0)
        ink = COST_INK_DARK if sum(rgb) > 1.2 else COST_INK_LIGHT
    dl = imgui.get_window_draw_list()
    dl.add_rect_filled(a, b, ui.u32(ground), h * 0.5)
    if c.ms is None:
        dl.add_rect(a, b, ui.u32(COST_FAINT), h * 0.5, 1.0)
    dl.add_text(imgui.ImVec2(a.x + pad, a.y + (h - size.y) * 0.5), ui.u32(ink), words)


def tint(hue: float, strength: float) -> tuple[float, float, float]:
    """A picture cable's colour with its picture's dominant `hue` (turns)
    bled into its red: red's hue moved by `TINT_SPAN` ×
    sin(2π (hue − red)) — a lean that is continuous all the way round: the
    yellow-green half leans toward orange (most at chartreuse, 90°), the
    blue-violet half toward rose (most at violet, 270°), and red and cyan,
    on the axis, not at all (so a cyan-ish moving picture never flips from
    one end to the other) — times how strongly the picture has a hue
    (`strength` over `TINT_FULL`, at most 1). Red's saturation and value
    are kept, so the cable is always a red."""
    h0, s0, v0 = colorsys.rgb_to_hsv(*RED_RGB)
    k = max(0.0, min(1.0, strength / TINT_FULL))
    lean = TINT_SPAN * math.sin(2.0 * math.pi * (hue - h0)) * k
    return colorsys.hsv_to_rgb((h0 + lean) % 1.0, s0, v0)


def cable_tints(st: dict, view: graphmodel.View) -> dict[str, imgui.ImVec4]:
    """This frame's tinted picture cables (cable id → colour) while the
    switch is lit: each picture cable whose maker has a hue read
    (of its source node's thumbnail). Empty while it
    is off, or with no thumbnails: every cable plain red. The hues are the
    client's ``hue`` pictures, a pin's own picture its read's (`View.pin_pictures`)."""
    client = st.get("thumbs")
    if not st.get("tint") or client is None:
        return {}
    out: dict[str, imgui.ImVec4] = {}
    for c in view.cables:
        if c.type != graphmodel.IMAGE:
            continue
        hit = view.owner(c.src_port)
        pin = view.pin_pictures.get(c.src_port)
        got = client.picture("hue", pin or thumb_name(hit[0])) if hit is not None else None
        if got is not None:
            out[c.id] = imgui.ImVec4(*tint(*got["hue"]), 1.0)
    return out


def backdrop_rect(origin: tuple[float, float], avail: tuple[float, float],
                  pic: tuple[int, int]) -> tuple[tuple[float, float], tuple[float, float]]:
    """Where picture `pic` (w, h) lies in a box at `origin`, `avail` big (a
    node's thumbnail): fitted whole and centred (letterboxed) —
    (top-left, bottom-right), screen pixels."""
    aw, ah = max(avail[0], 1.0), max(avail[1], 1.0)
    pw, ph = max(pic[0], 1), max(pic[1], 1)
    k = min(aw / pw, ah / ph)
    w, h = pw * k, ph * k
    x, y = origin[0] + (aw - w) / 2, origin[1] + (ah - h) / 2
    return (x, y), (x + w, y + h)


def backdrop_cover(pic: tuple[int, int], avail: tuple[float, float]
                   ) -> tuple[tuple[float, float], tuple[float, float]]:
    """The part of picture `pic` (w, h) that fills an area `avail` big with
    no bar on any side: scaled until it covers, centred, the overhang cut —
    (u0, v0), (u1, v1), fractions of the picture from its top-left."""
    aw, ah = max(avail[0], 1.0), max(avail[1], 1.0)
    pw, ph = max(pic[0], 1), max(pic[1], 1)
    k = max(aw / pw, ah / ph)
    fx, fy = aw / (pw * k), ah / (ph * k)
    return ((1 - fx) / 2, (1 - fy) / 2), ((1 + fx) / 2, (1 + fy) / 2)


def backdrop_placed(how: str, origin: tuple[float, float], avail: tuple[float, float],
                    pic: tuple[int, int]):
    """The picture behind the canvas by the Canvas node's fit `how`
    (`outputs.CANVAS_FITS`): (top-left, bottom-right) on screen and the part
    of the picture drawn there, (u0, v0), (u1, v1) from its top-left. fill:
    the whole area, the picture's overhang cut (`backdrop_cover`); fit: the
    whole picture, centred, bars beside it (`backdrop_rect`); stretch: the
    whole picture on the whole area."""
    full = (origin[0] + avail[0], origin[1] + avail[1])
    if how == "fit":
        return (*backdrop_rect(origin, avail, pic), (0.0, 0.0), (1.0, 1.0))
    if how == "stretch":
        return (origin, full, (0.0, 0.0), (1.0, 1.0))
    return (origin, full, *backdrop_cover(pic, avail))


def canvas_look(panel) -> tuple[bool, float, int]:
    """The Canvas node's values as the panel's client reads them
    (`output.canvas.on`, `.alpha`, `.fit`): whether its picture lies behind the
    canvas, how strongly, and how it meets the canvas (an index into
    `CANVAS_FITS`); the defaults on a deck that has none."""
    client = ui_client.of(panel)
    if client is None or client.describe(CANVAS_ON) is None:     # (described once: kept)
        return True, CANVAS_ALPHA, 0
    on, alpha, fit = (client.base(pid) for pid in (CANVAS_ON, CANVAS_ALPHA_ID, CANVAS_FIT_ID))
    return (True if on is None else bool(on), CANVAS_ALPHA if alpha is None else float(alpha),
            0 if fit is None else int(fit))


def _backdrop(panel, st: dict, origin, avail) -> bool:
    """The Canvas node's picture behind the canvas this frame (and asked
    for again next frame): drawn on the page's own draw list before the editor opens, so
    the editor's ground — faded by `_canvas` — and every node lie over it.
    It lies in `avail`, the whole canvas under the rail and the side pane, as the
    Canvas node's fit says (`backdrop_placed`). The picture is the client's
    ``canvas`` picture ``backdrop``. True when it was drawn."""
    client = ui_client.of(panel)
    on, _alpha, fit = canvas_look(panel)
    # off air it is always behind the canvas: nothing else draws that deck
    if client is None or not (on or panel_off_air(panel)):
        return False
    client.ask_pictures("canvas", ["backdrop"])
    pic = client.picture("canvas", "backdrop")
    if pic is None:
        return False
    a, b, (u0, v0), (u1, v1) = backdrop_placed(
        CANVAS_FITS[min(max(fit, 0), len(CANVAS_FITS) - 1)], origin, avail, pic["size"])
    # GL's rows: bottom first, so the picture is drawn upside down in v
    imgui.get_window_draw_list().add_image(
        imgui.ImTextureRef(pic["glo"]), imgui.ImVec2(*a), imgui.ImVec2(*b),
        imgui.ImVec2(u0, 1 - v0), imgui.ImVec2(u1, 1 - v1))
    return True


def monitor_rect(origin: tuple[float, float], avail: tuple[float, float],
                 pic: tuple[int, int]) -> tuple[tuple[float, float], tuple[float, float]]:
    """Where the on-air inset lies: `MONITOR_W` of the
    canvas's width at its top-right corner, a margin in, the picture's
    aspect kept — and no taller than `avail`'s height leaves, a margin in
    (on a narrow page `avail` stops above the side pane's band),
    narrowed to keep the aspect — (top-left, bottom-right), screen pixels."""
    pad = 8.0
    aspect = max(pic[1], 1) / max(pic[0], 1)
    w = max(avail[0] * MONITOR_W, 32.0)
    w = max(min(w, (avail[1] - 2 * pad) / aspect), 1.0)
    h = w * aspect
    x, y = origin[0] + avail[0] - w - pad, origin[1] + pad
    return (x, y), (x + w, y + h)


def _monitor(panel, origin, avail) -> None:
    """While the panel is on the deck off air: a red frame round
    the canvas, and what is on air in its corner — over the nodes, framed red — and
    asked for again next frame. On the page's list, clipped to the canvas, so a popup
    or a tooltip lies over them; `replay` cuts them out (`panel:graph` is no place
    for either)."""
    client = ui_client.of(panel)
    if client is None or not panel_off_air(panel):
        return
    dl = imgui.get_window_draw_list()
    edge = OFF_AIR_FRAME / 2
    dl.push_clip_rect(imgui.ImVec2(*origin),
                      imgui.ImVec2(origin[0] + avail[0], origin[1] + avail[1]), True)
    try:
        dl.add_rect(imgui.ImVec2(origin[0] + edge, origin[1] + edge),
                    imgui.ImVec2(origin[0] + avail[0] - edge, origin[1] + avail[1] - edge),
                    imgui.get_color_u32(ui.RED), 0.0, OFF_AIR_FRAME)
        on = next((d["name"] for d in (client.decks() or {"decks": ()})["decks"]
                   if d["on_air"]), "")
        _inset(client, dl, origin, avail, on)
    finally:
        dl.pop_clip_rect()


def _inset(client, dl, origin, avail, deck: str) -> None:
    """What is on air (the client's ``canvas`` picture ``on_air``), in the
    canvas's corner, and which deck that is."""
    client.ask_pictures("canvas", ["on_air"])
    pic = client.picture("canvas", "on_air")
    if pic is None:
        return
    a, b = monitor_rect(origin, avail, pic["size"])
    dl.add_image(imgui.ImTextureRef(pic["glo"]), imgui.ImVec2(*a), imgui.ImVec2(*b),
                 imgui.ImVec2(*pic["uv0"]), imgui.ImVec2(*pic["uv1"]))
    dl.add_rect(imgui.ImVec2(*a), imgui.ImVec2(*b), imgui.get_color_u32(ui.RED), 0.0, 2.0)
    dl.add_text(imgui.ImVec2(a[0] + 4, a[1] + 2), imgui.get_color_u32(ui.RED), f"on air · {deck}")
    m = imgui.get_mouse_pos()
    if a[0] <= m.x < b[0] and a[1] <= m.y < b[1]:
        ui.tooltip(MONITOR_TIP)


def _place(panel, st: dict, view: graphmodel.View) -> None:
    """Every node where it belongs this frame: the loadable patch's or the meta controller's
    position, else where it already sits on the canvas, else the free spot
    nearest its place in the flow layout (`_settle`); set on the canvas
    only when that differs from what was last set, so a node being dragged
    is left alone. The layout never moves a node that is on the canvas: a
    node dragged away leaves its spot empty (no layout runs on
    its own) — only a new loadable patch, or the head's **tidy** (`tidy`, which
    forgets the positions in both maps), lays
    them out."""
    if st["tidy"]:
        st["tidy"] = False
        tidy(panel, st, view)
    pm = _maps(panel)[0]
    laid_for = (pm.token, pm.serial) if pm is not None else None
    if st.get("layout_of") != laid_for:       # another preset, or a load: its own layout
        st["layout_of"] = laid_for
        st["sat"] = {}
        st["group_open"] = None
    sat = st.setdefault("sat", {})
    _regroup(panel, st, view)
    pre, show = _layouts(panel)
    px, py = panned(st)                        # the canvas as the fingers moved it (whole units)
    stored = {**(show or {}), **(pre or {})}
    k = (id(view), frozenset(st["open"]),
         frozenset(st["unfolded"]), frozenset(st.get("revealed", ())), frozenset(st.get("hide", ())),
         tuple(sorted((n, tuple(xy)) for n, xy in stored.items())))
    held = st.get("auto")
    if held is None or held[0] != k:          # the layout, kept while nothing moves it
        held = st["auto"] = (k, laid_out(st, view, stored))
    lay = held[1]
    auto = lay.nodes
    applied = st["applied"]
    px, py = panned(st)                        # the canvas as the fingers moved it
    in_hand = (st.get("carry") or {}).get("at", {})
    _settle(st, view, stored, auto, in_hand)
    for n in view.nodes:
        if not drawn_node(st, n):              # an idle node is not on the canvas
            continue
        xy = stored.get(n.id) or sat[n.id]
        sat.setdefault(n.id, (float(xy[0]), float(xy[1])))
        xy = in_hand.get(n.id, xy)             # carried: under the pointer
        target = (float(xy[0]) + px, float(xy[1]) + py)
        if applied.get(n.id) != target:
            ed.set_node_position(ed.NodeId(_id(st, "n:" + n.id)), imgui.ImVec2(*target))
            applied[n.id] = target
    _place_groups(panel, st, view, applied, px, py)


def _settle(st: dict, view: graphmodel.View, stored: dict, auto: dict, in_hand: dict) -> None:
    """A place in `st["sat"]` for every node that appeared since the last
    frame and that no layout map (`stored`) places: where it sat when it was
    last drawn, else its place in the flow layout (`auto`) — or the nearest
    spot to that (`ui_graph_layout.nearest_free`) clear of what is drawn. No
    node already on the canvas moves. A folded group's members are on the
    canvas as its node (one with no place anywhere, an idle one, has no part
    in it), and a group that appears whole takes its place as one block.
    Nothing is searched in a frame where no node appears."""
    sat, fold = st["sat"], graphmodel.folded(view)
    on = {n.id: n for n in view.nodes if drawn_node(st, n) or (
        n.id in fold and any(m.get(n.id) for m in (in_hand, stored, sat, auto)))}
    was = st.get("on_canvas")
    was = sat.keys() if was is None else was
    st["on_canvas"] = frozenset(on)
    fresh = {nid for nid in on if not stored.get(nid) and not (nid in was and nid in sat)}
    if not fresh:
        return
    at = {nid: in_hand.get(nid) or stored.get(nid) or sat.get(nid) or auto.get(nid) or (0.0, 0.0)
          for nid in on}

    def size(nid: str) -> tuple[float, float]:
        h = ui_graph_layout.height(on[nid], st["unfolded"], collapsed(st, nid))
        if nid in fresh:
            return NODE_W, h
        w, drawn = _size(st, nid)
        return max(NODE_W, w), max(h, drawn)

    def node_box(nid: str) -> ui_graph_layout.Box:
        (x, y), (w, h) = at[nid], size(nid)
        return float(x), float(y), x + w, y + h

    def group_box(g, ids: list[str]) -> ui_graph_layout.Box:
        """`g` as it is drawn with its members `ids`: its region, or its folded node."""
        if g.open and (area := group_area(st, g, {nid: at[nid] for nid in ids}, size)):
            return area
        x, y = (min(float(at[nid][i]) for nid in ids) for i in (0, 1))
        w, h = _size(st, g.id)
        return x, y, x + max(NODE_W, w), y + max(ui_graph_layout.folded_height(g), h)

    # what is taken, each box with the group whose region it is: no bar to its own members
    taken = [(None, node_box(nid)) for nid in on if nid not in fresh and nid not in fold]
    # what is to be placed: a whole group, or a node; and a folded group's new members
    blocks: list[tuple[graphmodel.VGroup | None, list[str]]] = []
    joined: list[tuple[graphmodel.VGroup, list[str], list[str]]] = []
    alone: dict[str, str | None] = {nid: None for nid in on if nid in fresh}
    for g in view.groups:
        ids = [m.id for m in g.members if m.id in on]
        held = [nid for nid in ids if nid not in fresh]
        new = [nid for nid in ids if nid in fresh]
        if held and g.open:
            taken.append((g.id, group_box(g, held)))
            alone.update(dict.fromkeys(new, g.id))
            continue
        if held and new:
            joined.append((g, held, new))
        if held and (not new or any(nid in was for nid in held)):
            taken.append((g.id, group_box(g, held)))
        elif new and not held:
            blocks.append((g, new))
        for nid in new:
            alone.pop(nid, None)
    blocks += [(None, [nid]) for nid in alone]

    def spread(held: list[str], new: list[str], walls: list[ui_graph_layout.Box]) -> None:
        """Members `new` at their own places or the nearest clear of `held`, each other and `walls`."""
        inside = [node_box(nid) for nid in held] + walls
        for nid in new:
            at[nid] = wish[nid]
            x0, y0, x1, y1 = node_box(nid)
            at[nid] = sat[nid] = ui_graph_layout.nearest_free((x0, y0), (x1 - x0, y1 - y0), inside)
            inside.append(node_box(nid))

    # A folded group's node is at its members' top-left, so what joins one that is drawn goes
    # right of and below that corner. One not drawn yet, some of its members placed by a layout
    # map, is where they and the others' own places put it, unless something is there.
    wish = dict(at)
    for g, held, new in joined:
        drawn = any(nid in was for nid in held)
        if not drawn:
            spread(held, new, [])
            x0, y0, x1, y1 = group_box(g, held + new)
            clear = ui_graph_layout.nearest_free(
                (x0, y0), (x1 - x0, y1 - y0), [b for _, b in taken]) == (x0, y0)
        if drawn or not clear:
            x0, y0, *_ = group_box(g, held)
            edge, far = ui_graph_layout.CLEAR, 1e7
            spread(held, new, [(-far, -far, x0 - edge, far), (-far, -far, far, y0 - edge)])
        if not drawn:
            taken.append((g.id, group_box(g, held + new)))

    def settle(g, ids: list[str], only_free: bool) -> bool:
        x0, y0, x1, y1 = group_box(g, ids) if g is not None else node_box(ids[0])
        own = alone.get(ids[0])
        x, y = ui_graph_layout.nearest_free(
            (x0, y0), (x1 - x0, y1 - y0), [b for gid, b in taken if gid is None or gid != own])
        if only_free and (x, y) != (x0, y0):
            return False
        for nid in ids:
            at[nid] = sat[nid] = (float(at[nid][0]) + x - x0, float(at[nid][1]) + y - y0)
        taken.append((None, (x, y, x + x1 - x0, y + y1 - y0)))
        return True

    # those whose own place is free take it before any other looks for one
    for g, ids in [b for b in blocks if not settle(*b, only_free=True)]:
        settle(g, ids, only_free=False)


def _moved(panel, st: dict, view: graphmodel.View) -> None:
    """A node dropped somewhere new is put there on this panel (`_put`, over
    the map it lives in, `graphview.home`) — once the mouse lets go."""
    if imgui.is_mouse_down(imgui.MouseButton_.left):
        return
    applied = st["applied"]
    carried = _moved_groups(panel, st, view, applied)    # a group's drop first
    moves = []
    for n in view.nodes:
        if not drawn_node(st, n) or n.id in carried:   # an idle node is not drawn
            continue
        p = ed.get_node_position(ed.NodeId(_id(st, "n:" + n.id)))
        now = (float(round(p.x)), float(round(p.y)))
        was = applied.get(n.id)
        if was is None or (round(was[0]), round(was[1])) == now:
            continue
        moves.append((n, now))
    # ungroup one — every member dropped outside its region (the
    # regions as they were before this drop) leaves in one undo step
    left = {n.id: out for n, now in moves
            if (out := _left_group(st, view, n, now, applied)) is not None}
    if left:
        leave_groups(panel, list(left.values()))
    for n, now in moves:
        applied[n.id] = now
        px, py = panned(st)                     # saved in layout units, not panned ones
        _put(panel, n, (now[0] - px, now[1] - py))
        # (an effect or any picture node: the node the mouse went down on, let go
        # alone, as the drag lit it
        # — several selected nodes moved together only move; a member that
        # left its group by this drop is spliced too, a second step)
        press = st.get("press")
        if (press is not None and press[0] == n.id and not _with_others(st, n.id)
                and (n.kind == "modifier" or n.kind in graphmodel.FRAME_VKINDS)):
            plan = st.get("press_plan")
            if plan is not None and plan.get("node") == n.id:
                drop_plan(panel, view, plan)    # what the glow showed, exactly
            else:
                size = ed.get_node_size(ed.NodeId(_id(st, "n:" + n.id)))
                dropped(panel, view, n.id, (now[0] + size.x / 2, now[1] + size.y / 2),
                        (size.x, size.y), lift_held(), zoom=st.get("zoom", 1.0))
    st["press"] = None
    st["press_plan"] = None


def _home_map(panel, n: graphmodel.VNode):
    """The layout map node `n`'s position is saved in: the loaded patch's
    for one of its own nodes, or one its map already places (a new loadable
    patch's All outputs); else the meta controller's. Which map holds it is the read's
    (`VNode.home`)."""
    pre, show = _maps(panel)
    if pre is not None and (n.home == graphmodel.PATCH_SECTION
                            or n.id in (own_layout(panel).placed(pre))):
        return pre
    return show


def _canvas(panel, st: dict, view: graphmodel.View, size: imgui.ImVec2,
            through: float = 0.0) -> None:
    """The editor, its ground faded to 1 − `through` over the backdrop."""
    view_file = start_view(panel.graph_start_zoom) if st["editor"] is None else ""
    if st["editor"] is None and getattr(panel, "graph_fit", True):
        ask_fit(st, instant=True)       # the canvas opens with every node in view
    ed.set_current_editor(editor(panel, view_file))
    keep_corner(st, (size.x, size.y))
    try:
        if through > 0.0:
            bg = ed.get_style().color_(ed.StyleColor.bg)
            ed.push_style_color(ed.StyleColor.bg, imgui.ImVec4(bg.x, bg.y, bg.z, bg.w * (1.0 - through)))
        ed.push_style_color(ed.StyleColor.grid, imgui.ImVec4(0.0, 0.0, 0.0, 0.0))
        corner = imgui.get_cursor_screen_pos()
        ed.begin("##graph", size)
    finally:        # whatever happens, the editor never holds a file a later frame could save into
        if view_file:
            _start_view_read(st["editor"], view_file)
    # the canvas point at the view's top-left corner, kept for
    # what a new loadable patch lays out where you are looking (`in_view`)
    seen = ed.screen_to_canvas(corner)
    st["seen"] = (float(seen.x), float(seen.y))
    st["zoom"] = ed.get_current_zoom() or 1.0   # canvas units a screen px, for the pins' hit rects
    # The editor's own mark for a hovered pin is a translucent box over the
    # whole hit rect, which a stub's reach past the node makes far bigger
    # than the pin: it is switched off here, and `_pin` draws a ring on the
    # square itself instead. Which pin that is comes from the editor, whose
    # hit test knows the grown rect the pointer is really in.
    clear = imgui.ImVec4(0, 0, 0, 0)
    ed.push_style_color(ed.StyleColor.pin_rect, clear)
    ed.push_style_color(ed.StyleColor.pin_rect_border, clear)
    # a wire the page strokes is lit by the page (`_wire_pointer`): the
    # widget's marks on its own link under it, which lies elsewhere, are off
    own_wires = st["wire_style"] in OWN_STYLES
    if own_wires:
        ed.push_style_color(ed.StyleColor.hov_link_border, clear)
        ed.push_style_color(ed.StyleColor.sel_link_border, clear)
    st["pin_hot"] = _hovered_pin(st)
    # the canvas rect on screen this frame (what a thumbnail
    # is wanted for), and where the thumbnails come from
    far = ed.screen_to_canvas(imgui.ImVec2(corner.x + size.x, corner.y + size.y))
    st["seen_rect"] = (st["seen"], (float(far.x), float(far.y)))
    # (the client the pictures are read through: `picture_sources`)
    st["thumbs"] = picture_sources(panel)
    st["thumb_hover"] = st["chip_hover"] = None
    st["map_panel"] = panel             # (whose client a shape node's map view reads)
    imgui.push_font(None, ui.FONT_BASE * graphmodel.SCALE)    # the canvas's own text size
    density = imgui.internal.get_font_rasterizer_density()
    imgui.internal.set_font_rasterizer_density(held_density(st, canvas_density(density, st["zoom"])))
    _dots(st)                           # the ground, behind everything
    _carry(panel, st, view)             # a node in hand, under the pointer
    _place(panel, st, view)
    lay = st["auto"][1]
    st["regions"] = {}
    for g in view.groups:               # an open group's region, under its nodes
        if g.open:
            _region(st, g)
    st["errors"] = effect_errors(panel, view)
    drawn: set[str] = set()
    # a pin's place is this frame's or nothing — a pin not drawn
    # (a collapsed node's port) is never a drop target 300 units off the wire
    st["pin_xy"] = {}
    st["cost_drawn"] = set()
    _set_detail(st, view)               # how much of each node is drawn
    _note_hot(st)                       # whose widgets are drawn (`hot`)
    for n in view.nodes:
        if drawn_node(st, n):
            with _cost_style(st, n):    # nothing pushed with the chip off
                _node_shown(st, n, drawn)
            if st["cost"]:
                st["cost_drawn"].add(n.id)
    for g in view.groups:               # a folded group's node, an open one's title
        if g.open:
            _region_title(panel, st, g)
        else:
            _group_node(panel, st, view, g, drawn)
    if st["cost"]:                      # the badges, over the nodes just drawn
        for n in view.nodes:
            if n.id in st["cost_drawn"]:
                _cost_badge(st, n)
    _want_thumbs(st, view)              # after the nodes, their sizes known
    if st["thumbs"] is not None:
        # the hues while the switch is lit, none from the frame it goes off
        st["thumbs"].ask_pictures("hue", ["on"] if st["tint"] else [])
    _spot(st, view)                     # a go-to's ring
    _select(st, view)                   # the FX page's selection, here too
    _drag_preview(panel, st, view)      # a dragged node's cable, lit below
    _carry_drop(panel, st, view)        # a node in hand: its cable lit, a click puts it down
    # one wire per pair of collapsed nodes; an expanded node's leave its ports
    singles, bundles = _wiring(st, view)
    st["tints"] = cable_tints(st, view)
    wires = 0
    st["curves"] = {}
    held: list = []

    def boxes() -> list:
        if not held:
            held.append(_node_boxes(st, view))
        return held[0]

    style = st["wire_style"]
    ends = [*((c.id, a, b) for c, a, b in singles),
            *((b.id, b.src_port, b.dst_port) for b in bundles)]
    st["wire_faint"] = _wire_faint(st, view, ends)
    lanes = wire_lanes(view, st["pin_xy"], ends) if style in (TRACK, STEP) else {}
    for c, a, b in singles:
        if a in drawn and b in drawn:
            own = style != CURVE and _wire_points(st, c.id, a, b, boxes, lanes)
            if c.kind == graphmodel.LISTEN:
                _dash_stroke(st, c.id, a, b, *_cable(st, c, a, b))
            elif not own:
                _cable(st, c, a, b)
            else:
                _wire_stroke(st, c.id, *_cable(st, c, a, b))
            wires += 1
    st["bundles"] = {}
    for b in bundles:
        if b.src_port in drawn and b.dst_port in drawn:
            if style == CURVE or not _wire_points(st, b.id, b.src_port, b.dst_port,
                                                    boxes, lanes):
                _stripe(st, b, b.src_port, b.dst_port)
                _bundle(st, b, b.src_port, b.dst_port)
            else:
                _wire_stroke(st, b.id, *_bundle(st, b, b.src_port, b.dst_port))
                with _under_nodes():
                    _stripe(st, b, b.src_port, b.dst_port)
            st["bundles"][b.id] = b
            wires += 1
    st["wires"] = wires
    _wire_pointer(st)

    held = ui_routing._state(panel).pop("reveal", None)     # "Route a lane here…"
    if held is not None:
        reveal(st, view, held)
    _fit_when_asked(panel, st, view, lay, size)    # the open and a load: every node in view
    _sprout_settle(panel, st, view)     # the node the sprout menu added, wired
    _create(panel, st, view)
    _delete_key()
    _copy_paste(panel, st, view)        # ⌘C / ⌘V: a copy of the selected effect
    _tidy_key(panel, st)                # T and `: the tidy and the fit, from the keyboard
    _all_key(panel, st, view)           # C and ⇧C: every node collapsed, every node expanded
    _fade_key(panel)                    # X: the crossfade
    _delete(panel, st, view)
    _menus(panel, st, view)
    _hover(st, view, panel)
    _ribbon_over(panel, st, view)
    _moved(panel, st, view)
    imgui.internal.set_font_rasterizer_density(density)
    imgui.pop_font()
    ed.end()
    ed.pop_style_color(4 if own_wires else 2)       # the pin highlight, a link's marks
    ed.pop_style_color(2 if through > 0.0 else 1)    # the ground: its grid, and the bg it faded


def effect_errors(panel, view: graphmodel.View) -> dict[str, str]:
    """Each effect node whose file did not compile, by node id →
    the error (`ui_client.PanelClient.effect_errors`): its title is drawn in
    the error colour and its hover says it."""
    client = ui_client.of(panel)
    errors = client.effect_errors() if client is not None else {}
    if not errors:
        return {}
    return {n.id: errors[n.ref.effect] for n in view.nodes
            if graphmodel.is_a(n.ref, "Effect") and n.ref.effect in errors}


def _dot_walk(wide: float, high: float, dx: float, dy: float) -> tuple[int, int]:
    """How many dots a canvas rect `wide` × `high` canvas units takes at steps
    `dx` × `dy`, with one past each edge so a pan brings in no empty band."""
    return int(wide / dx) + 2, int(high / dy) + 2


def _dot_grid(base: float, zoom: float) -> tuple[float, float]:
    """One axis of the dot grid: its step in canvas units, and how far the dots
    halfway along it have faded in (0 → not there yet, 1 → as solid as the rest).

    The step doubles until two full-strength dots sit `DOT_MIN_PX` apart on
    screen. The grid below it — the dots the next doubling would leave out —
    fades in across that step rather than appearing all at once, so zooming
    thickens and thins the ground instead of switching it."""
    step = base
    while step < DOT_MIN_PX * zoom:
        step *= 2.0
    if step <= base:            # zoomed right in: nothing finer than the editor's own grid
        return step, 0.0
    half = DOT_MIN_PX / 2.0     # px: where the dots between come in, and where they are solid
    t = min(1.0, max(0.0, (step / 2.0 / zoom - half) / half))
    return step, t * t * (3.0 - 2.0 * t)    # smoothstep: no edge where the fade lands


def _dots(st: dict) -> None:
    """The canvas's ground: a dot at each crossing of the editor's grid, on the
    canvas's own draw list (canvas units inside the editor) before anything else,
    so behind every node. The editor's own ruled lines are pushed transparent
    around `ed.begin` — a grid of boxes behind the boxes that matter reads as
    noise; dots mark the same crossings and say where a node will snap.

    A dot keeps `DOT_R` screen px however far the canvas is zoomed; which dots
    are there, and how strongly, is `_dot_grid`'s per axis. The grid is walked at
    half its step wherever the dots between are visible: an even index along an
    axis is one of the step's own, an odd one is halfway, and a dot halfway along
    both fades with whichever axis has come in least. More dots than `DOT_MAX`
    and the fade is dropped — the step's own dots are the grid, and still drawn."""
    (x0, y0), (x1, y1) = st["seen_rect"]
    zoom = st["zoom"] or 1.0            # canvas units a screen px
    size = ed.get_style().grid_size
    sx, fx = _dot_grid(float(size.x) or 32.0, zoom)
    sy, fy = _dot_grid(float(size.y) or 32.0, zoom)
    dx = sx / 2.0 if fx > DOT_FLOOR else sx     # what the walk steps by
    dy = sy / 2.0 if fy > DOT_FLOOR else sy
    cols, rows = _dot_walk(x1 - x0, y1 - y0, dx, dy)
    if cols * rows > DOT_MAX:           # the fade is what costs: the grid itself is cheap
        dx, dy = sx, sy
        cols, rows = _dot_walk(x1 - x0, y1 - y0, dx, dy)
    if cols <= 0 or rows <= 0 or cols * rows > DOT_MAX:
        return
    k = ui.TEXT
    # by index parity: (even, even) is the step's own crossing, the rest are halfway
    ax = (1.0, fx if dx < sx else 1.0)
    ay = (1.0, fy if dy < sy else 1.0)
    paint = [[ui.u32(imgui.ImVec4(k.x, k.y, k.z, DOT_ALPHA * min(ax[i], ay[j])))
              for j in (0, 1)] for i in (0, 1)]
    dl = imgui.get_window_draw_list()
    # a square, not a circle: imgui draws no circle under half a unit, and a dot
    # this small is zoomed in to a square's few px anyway — at a third of the mesh
    r = DOT_R * zoom
    # the walk starts on a crossing of the step itself, so an even index is one
    first_x = math.floor(x0 / sx) * sx
    first_y = math.floor(y0 / sy) * sy
    for i in range(cols):
        x, row = first_x + i * dx, paint[i & 1]
        for j in range(rows):
            y = first_y + j * dy
            dl.add_rect_filled(imgui.ImVec2(x - r, y - r), imgui.ImVec2(x + r, y + r), row[j & 1])


def _fit_on_a_load(panel, st: dict, view: graphmodel.View) -> None:
    """Another loadable patch on the canvas — its name and its graph both
    new within `FIT_TOGETHER` frames (a load, a new, the other deck's), not
    a save as (the name alone) nor an edit (the graph alone) — asks for
    every node in view. The name and the deck are the read's (`View.landing`),
    the graph its epoch."""
    name, spec = view.landing, view.epoch
    now = imgui.get_frame_count()
    seen = st.get("fit_seen")
    st["fit_seen"] = (name, spec)
    if seen is None:
        return
    moved = st.setdefault("fit_moved", {})
    if seen[0] != name:
        moved["name"] = now
    if seen[1] != spec:
        moved["spec"] = now
    if len(moved) == 2:
        if abs(moved["name"] - moved["spec"]) <= FIT_TOGETHER and getattr(panel, "graph_fit", True):
            ask_fit(st)
        moved.clear()
    elif moved and now - next(iter(moved.values())) > FIT_TOGETHER:
        moved.clear()


def ask_fit(st: dict, instant: bool = False) -> None:
    """Ask the canvas to bring every node into view, centred in what the
    pane leaves of it (`_fit_when_asked`), `FIT_WAIT` frames on: a new
    loadable patch's nodes are placed on its first frame and measured on
    the next. `instant`: no glide (the launch)."""
    st["fit"] = {"wait": FIT_WAIT, "tries": FIT_TRIES, "instant": instant}


GO_LEGIBLE = 0.6         # screen px a canvas unit: zoomed further out, a go-to zooms back in
SPOT_S = 1.4             # seconds a go-to's ring takes to fade
SPOT_PAD = 7.0           # canvas units from the node to its ring
SPOT_W = 2.5             # the ring's line


def stand_in(st: dict, view: graphmodel.View, nid: str) -> str | None:
    """The editor name of what the canvas draws for node or group `nid`: the
    node itself, the folded group or folded interface that stands for it, a
    group's own node or its open region's title. None for an id the view
    does not hold, and for a node that is not drawn."""
    g = view.group(nid)
    if g is not None:
        return "n:" + (region_id(g.id) if g.open else g.id)
    n = view.node(nid)
    if n is None:
        return None
    cluster = graphmodel.folded_clusters(view).get(n.id)
    if cluster is not None:
        return "n:" + cluster.id
    g = graphmodel.folded(view).get(n.id)
    if g is not None:
        return "n:" + g.id
    return "n:" + n.id if drawn_node(st, n) else None


def frame_on(panel, nid: str, instant: bool = False) -> bool:
    """Ask the canvas to centre node or group `nid` in what the rail and the
    pane leave of it, the selection left as it is. The zoom stays where it is while a
    node's words can be read (`GO_LEGIBLE`); from further out it comes in
    to the canvas's opening zoom. False where nothing is drawn for `nid`."""
    st, view = _state(panel), view_of(panel)
    name = stand_in(st, view, nid) if view is not None else None
    if name is None:
        return False
    scale = 1.0 / max(st.get("zoom") or 1.0, 1e-3)
    start = float(getattr(panel, "graph_start_zoom", 1.0) or 1.0)
    st["fit"] = {"wait": FIT_WAIT, "tries": FIT_TRIES, "instant": instant, "only": [name],
                 "zoom": scale if scale >= GO_LEGIBLE else start, "exact": True}
    return True


def go_to(panel, nid: str) -> bool:
    """Select node or group `nid` as a click on it does, so the pane shows
    it (`_select`), open the side pane if it is shut, centre the node
    (`frame_on`) and ring it for `SPOT_S`. A node the canvas leaves off
    (idle, or outside the patch-only view) is brought on first
    (`reveal_node`). False for an id the view does not hold."""
    st, view = _state(panel), view_of(panel)
    if view is None:
        return False
    g, n = view.group(nid), view.node(nid)
    if g is None and n is None:
        return False
    if g is not None:
        st["select_group"] = g.id
    else:
        if stand_in(st, view, nid) is None:
            reveal_node(st, nid)
            st["hide"] = hidden_ids(st, view)
        st["select_node"] = nid
    st["select_pick"] = True
    ui_nav.put(panel, "ui.side", True)
    frame_on(panel, nid)
    st["spot"] = {"id": nid, "t0": imgui.get_time()}
    return True


def _spot(st: dict, view: graphmodel.View) -> None:
    """Inside the editor, the nodes drawn: the ring a go-to asked for
    (`go_to`), round what stands for its node, in the one red with a soft
    halo, fading over `SPOT_S`."""
    ask = st.get("spot")
    if not ask:
        return
    a = 1.0 - (imgui.get_time() - ask["t0"]) / SPOT_S
    if a <= 0.0:
        st["spot"] = None
        return
    name = stand_in(st, view, ask["id"])
    if name is None:
        return
    k = ed.NodeId(_id(st, name))
    p, sz = ed.get_node_position(k), ed.get_node_size(k)
    if sz.x <= 0:
        return
    dl = ed.get_node_background_draw_list(k)
    r = ed.get_style().node_rounding
    for grow, width, alpha in ((SPOT_PAD + 6.0, 6.0, 0.10), (SPOT_PAD + 3.0, 4.0, 0.22),
                               (SPOT_PAD, SPOT_W, 1.0)):
        dl.add_rect(imgui.ImVec2(p.x - grow, p.y - grow),
                    imgui.ImVec2(p.x + sz.x + grow, p.y + sz.y + grow),
                    ui.u32(imgui.ImVec4(ui.RED.x, ui.RED.y, ui.RED.z, alpha * a)),
                    r + grow, width)


def fit_box(content: tuple[float, float, float, float], canvas: tuple[float, float],
            pane: tuple[str, float], most_zoom: float, left: float = 0.0,
            ) -> tuple[float, float, float, float]:
    """The canvas box (x0, y0, x1, y1, canvas units) the editor is to frame
    so `content` sits centred in the part of the canvas the pane leaves —
    `pane` is ("beside", its width) or ("below", its height), in screen px —
    and `left` is the rail's width over its left edge —
    never larger on screen than `most_zoom` px a unit. The box has the
    canvas's own aspect, so the editor's fit maps it onto the canvas
    whole: the content's box grown to the visible part's aspect (and to
    that part's size at `most_zoom`), then out under the pane and the rail. Pure."""
    x0, y0, x1, y1 = content
    cw, ch = max(canvas[0], 1.0), max(canvas[1], 1.0)
    side, cut = pane
    cw_free = max(cw - left, 1.0)
    vw, vh = ((max(cw_free - cut, 1.0), ch) if side == "beside"
              else (cw_free, max(ch - cut, 1.0)))
    w, h = max(x1 - x0, 1.0), max(y1 - y0, 1.0)
    z = max(most_zoom, 1e-3)
    w, h = max(w, vw / z), max(h, vh / z)
    if w / h > vw / vh:                 # wider than the visible part: taller
        h = w * vh / vw
    else:
        w = h * vw / vh
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    bx0, by0 = mx - w / 2, my - h / 2
    unit = w / vw                       # canvas units a screen px
    bx1 = bx0 + (w * cw_free / vw if side == "beside" else w)
    return (bx0 - left * unit, by0, bx1, by0 + (h if side == "beside" else h * ch / vh))


def inside_margin(box: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """`box` less the margin the editor's own framing adds back
    (`navigate_to_selection` grows what it frames by a twentieth of its
    longer side, each way), so the view lands on `box` itself. Pure."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    e = max(w, h) / 22.0
    if 2 * e >= min(w, h):
        return box
    return (x0 + e, y0 + e, x1 - e, y1 - e)


def _content_ids(st: dict, view: graphmodel.View, lay) -> list[str]:
    """The editor names of what the canvas draws: its nodes and its groups
    (folded, or an open one's title)."""
    names = ["n:" + n.id for n in view.nodes if drawn_node(st, n)]
    names += ["n:" + (region_id(g.id) if g.open else g.id) for g in view.groups]
    return names


def _fit_when_asked(panel, st: dict, view: graphmodel.View, lay, size: imgui.ImVec2) -> None:
    """Inside the editor, after the nodes: what `ask_fit` asked, once its
    wait is out and every node is measured (else again next frame, up to
    `FIT_TRIES`, then on those measured). The binding has no zoom setter, so the box `fit_box` says
    is marked by two invisible corner nodes, selected with the content and
    framed (`navigate_to_selection`, zooming in as well as out); the
    selection — nodes and cables — is then put back as it was."""
    ask = st.get("fit")
    if not ask:
        return
    if ask["wait"] > 0:
        ask["wait"] -= 1
        return
    ids = [ed.NodeId(_id(st, k)) for k in ask.get("only") or _content_ids(st, view, lay)]
    every = [(ed.get_node_position(k), ed.get_node_size(k)) for k in ids]
    boxes = [(p, z) for p, z in every if z.x > 0 and z.y > 0]
    if len(boxes) < len(every) or not boxes:    # a node not measured yet: next frame
        ask["tries"] -= 1
        if ask["tries"] > 0 or not boxes:
            if ask["tries"] <= 0:
                st.pop("fit", None)
            return
    content = (min(p.x for p, _ in boxes), min(p.y for p, _ in boxes),
               max(p.x + z.x for p, z in boxes), max(p.y + z.y for p, z in boxes))
    box = fit_box(content, (size.x, size.y), st.get("pane_takes") or ("beside", 0.0),
                  ask.get("zoom") or float(getattr(panel, "graph_start_zoom", 1.0) or 1.0),
                  float(st.get("rail_takes") or 0.0))
    if ask.get("exact"):
        box = inside_margin(box)
    st.pop("fit", None)
    held = list(ed.get_selected_nodes())           # (clear_selection takes the cables too)
    held_links = list(ed.get_selected_links())
    clear = imgui.ImVec4(0, 0, 0, 0)
    ed.push_style_color(ed.StyleColor.node_bg, clear)
    ed.push_style_color(ed.StyleColor.node_border, clear)
    ed.push_style_var(ed.StyleVar.node_padding, imgui.ImVec4(0, 0, 0, 0))
    corners = []
    for key, (x, y) in ((FIT_A, (box[0], box[1])), (FIT_B, (box[2] - 1.0, box[3] - 1.0))):
        k = ed.NodeId(_id(st, key))
        ed.set_node_position(k, imgui.ImVec2(x, y))
        ed.begin_node(k)
        imgui.dummy(imgui.ImVec2(1, 1))
        ed.end_node()
        corners.append(k)
    ed.pop_style_var()
    ed.pop_style_color(2)
    ed.clear_selection()
    for k in ids + corners:
        ed.select_node(k, True)
    ed.navigate_to_selection(True, 0.0 if ask["instant"] else -1.0)
    ed.clear_selection()
    for k in held:
        ed.select_node(k, True)
    for k in held_links:
        ed.select_link(k, True)


def pin_hit_size(zoom: float, row_h: float, pitch: float, min_px: float = MIN_PX,
                 pin: float = PIN) -> tuple[float, float]:
    """A pin's hit rect (width, height) in canvas units: its drawn square
    `pin`, grown so it is never under `min_px` on screen while the canvas
    is zoomed out (`zoom`: canvas units a screen pixel), and held to `pitch` across (the pins beside it, or a
    stub's reach) and `row_h` down (its row) — never under `pin` even
    when those are."""
    want = max(pin, min_px * zoom)
    return max(pin, min(want, pitch)), max(pin, min(want, row_h))


RING_GAP = 5.0              # a hovered pin's ring, out from the square's edge
RING_PEN = 1.5              # …its stroke
RING_RISE = 0.09            # …how long it takes to bloom, seconds


def _hovered_pin(st: dict) -> str | None:
    """The pin the editor's hit test has the pointer in, and how far its
    ring has bloomed (`st["ring"]`, 0…1) — stepped here, once a frame,
    whether or not that pin is drawn. A pin only keeps its bloom while it
    holds the hover: leave it, even for no pin at all, and it is back to
    nothing, so coming back to the pin last left blooms again instead of
    snapping open."""
    hot = st["names"].get(ed.get_hovered_pin().id())
    at, t = st.get("ring", (None, 0.0))
    held = hot is not None and at == hot
    st["ring"] = (hot, min(1.0, t + imgui.get_io().delta_time / RING_RISE) if held else 0.0)
    return hot


def _ring(st: dict, pin: str) -> float:
    """How far pin `pin`'s ring has bloomed, 0…1, eased out."""
    at, t = st.get("ring", (None, 0.0))
    return 0.0 if at != pin else 1.0 - (1.0 - t) ** 2


def _pin(st: dict, pin: str, kind, port: graphmodel.VPort, stub: str, drawn: set[str],
         room: tuple[float, float] = (PIN, graphmodel.ROW_H), grow: int = CENTRED) -> None:
    """One pin: a `PIN` square drawn, its hit rect `pin_hit_size` within
    `room` (across, down) — centred on the square, or (`grow`) out from
    its left or right edge, a stub's way past the node's edge where
    nothing competes; cables attach to the square.

    The editor ends a cable at the middle of the rect `pin_rect` gives it,
    not at `pin_pivot_rect`'s, so a hit rect grown out from one edge would
    drag the cable's end off the square with it. `pivot_alignment` says
    where in that rect the square's middle lies, and `pivot_size` makes the
    pivot a point, which puts the end back on the square whatever the hit
    grows to."""
    p0 = imgui.get_cursor_screen_pos()
    w, h = pin_hit_size(st.get("zoom", 1.0), room[1], room[0])
    hx = p0.x + PIN - w if grow == GROW_LEFT else p0.x if grow == GROW_RIGHT else p0.x - (w - PIN) / 2
    hy = p0.y - (h - PIN) / 2
    cx, cy = p0.x + PIN / 2, p0.y + PIN / 2
    ed.push_style_var(ed.StyleVar.pivot_alignment, imgui.ImVec2((cx - hx) / w, (cy - hy) / h))
    ed.push_style_var(ed.StyleVar.pivot_size, imgui.ImVec2(0.0, 0.0))
    ed.begin_pin(ed.PinId(_id(st, pin)), kind)
    imgui.dummy(imgui.ImVec2(PIN, PIN))
    ed.pin_rect(imgui.ImVec2(hx, hy), imgui.ImVec2(hx + w, hy + h))
    dl = imgui.get_window_draw_list()
    # lit: filled, in its wire's colour (a node's stub, where wires of
    # every colour meet, in none); unlit: an outline
    wire = st.get("lit", {}).get(pin)
    lit = wire is not None
    col = ui.u32(ui.DIM if not lit or graphmodel.is_stub(pin) else wire)
    p1 = imgui.ImVec2(p0.x + PIN, p0.y + PIN)
    if stub == graphmodel.BASE:           # base: a square (many setters, last touch wins)
        if lit:
            dl.add_rect_filled(p0, p1, col)
        else:
            dl.add_rect(p0, p1, col, 0.0, 1.5)
    elif stub == graphmodel.DEPTH:        # depth: a diamond
        quad = (imgui.ImVec2(cx, p0.y), imgui.ImVec2(p1.x, cy), imgui.ImVec2(cx, p1.y),
                imgui.ImVec2(p0.x, cy))
        if lit:
            dl.add_quad_filled(*quad, col)
        else:
            dl.add_quad(*quad, col, 1.5)
    else:                                # mod, a source, a render port: a disc
        c = imgui.ImVec2(cx, cy)
        if lit:
            dl.add_circle_filled(c, PIN / 2, col)
        else:
            dl.add_circle(c, PIN / 2, col, 0, 1.5)
    if st.get("pin_hot") == pin:        # hovered: a ring out of the square, in its own colour
        grown = _ring(st, pin)
        ring = COLOURS.get(port.type, ui.DIM)
        dl.add_circle(imgui.ImVec2(cx, cy), PIN / 2 + RING_GAP * grown,
                      ui.u32(imgui.ImVec4(ring.x, ring.y, ring.z, grown)), 0, RING_PEN)
    ed.end_pin()
    ed.pop_style_var(2)
    drawn.add(pin)
    if st.get("rec") is not None and (pin in st["wired"] or graphmodel.is_stub(pin)):  # `_node_shown`
        st["rec"].pins.append(((p0.x, p0.y), pin, kind, port, stub, room, grow))
    st["pin_xy"][pin] = (cx, cy)        # canvas units, inside the editor


def lit_pins(singles, bundles, st: dict | None = None) -> dict[str, imgui.ImVec4]:
    """The pins a wire ends on this frame (`graphmodel.wiring`'s answer),
    each with the colour of the first wire on it: a pin is drawn lit only
    while it is one, in its wire's colour, so a port whose cable is not
    drawn (its other end off the canvas) does not read as wired."""
    lit: dict[str, imgui.ImVec4] = {}
    for c, a, b in singles:
        k = _input_colour(st, c) or KIND_COLOURS.get(c.kind) or COLOURS.get(c.type, ui.DIM)
        lit.setdefault(a, k)
        lit.setdefault(b, k)
    for b in bundles:
        k = _bundle_colour(b, st)
        lit.setdefault(b.src_port, k)
        lit.setdefault(b.dst_port, k)
    return lit


def _wiring(st: dict, view: graphmodel.View):
    """`graphmodel.wiring` for this frame, kept while the view and the
    expanded nodes hold (only the bundles' readings move each frame)."""
    lay = st["auto"][1] if st.get("auto") else laid_out(st, view)
    k = (id(view), frozenset(st["open"]), id(lay))
    held = st.get("wiring")
    if held is None or held[0] != k:
        held = st["wiring"] = (k, graphmodel.wiring(
            view, lambda nid: collapsed(st, nid), lambda c: drawn_cable(st, c),
            lambda nid: _drawn_id(st, view, nid),
            folded={**graphmodel.folded(view), **graphmodel.folded_clusters(view)}))
    else:
        graphmodel.readings(held[1][1])
    return held[1]


def _same_row(a, b) -> bool:
    """Do `a` and `b` name the same row (`graphmodel.row_key`: a `RowRef`, or
    a row the routing page hands over)? False when either is None."""
    return a is not None and b is not None and graphmodel.row_key(a) == graphmodel.row_key(b)


def wire_of(st: dict, view: graphmodel.View, b) -> str | None:
    """The drawn wire a row's cable is this frame: its bundle's id, or its
    own cable's id; None while it is not drawn."""
    c = next((x for x in view.cables if x.kind == "route" and _same_row(x.ref, b)), None)
    if c is None:
        return None
    bundle = next((x for x in st["bundles"].values() if any(y is c for y in x.cables)), None)
    return bundle.id if bundle is not None else c.id


def reveal(st: dict, view: graphmodel.View, b) -> str | None:
    """A route just made elsewhere ("Route a lane here…"):
    select the wire it is drawn in — its bundle, or its own cable — and
    bring it on screen; the side pane lists its row first (`st["focus"]`).
    Returns the wire's id, or None (not drawn)."""
    wid = wire_of(st, view, b)
    if wid is None:
        return None
    ed.clear_selection()
    ed.select_link(ed.LinkId(_id(st, "c:" + wid)))
    ed.navigate_to_selection(False)
    st["focus"] = b
    return wid


def _stub(st: dict, pin: str, kind, drawn: set[str]) -> None:
    """A node's single in or out stub: where its bundles and
    its collapsed render cables end, and where a drag lands to pick a port.
    Its hit grows outward, past the node's edge (an in stub left, an out
    stub right: the chevron and the label keep their room), and down to
    the title line."""
    _pin(st, pin, kind, graphmodel.VPort(pin, "", ""), "", drawn,
         room=(STUB_REACH, graphmodel.HEAD_H),
         grow=GROW_LEFT if kind == ed.PinKind.input else GROW_RIGHT)


def _ribbon_over(panel, st: dict, view: graphmodel.View) -> None:
    """What the ribbon holds over the canvas (`ui_ribbon.over_canvas`): the
    open nodes' param rows and the nodes themselves, by their boxes, and an
    outline round the one it would land on."""
    if not ui_ribbon.holding(panel) or st.get("over_details") or _menu_up():
        return
    at = imgui.get_mouse_pos()          # canvas units, inside the editor
    (x0, y0), (x1, y1) = st["seen_rect"]
    if not (x0 <= at.x < x1 and y0 <= at.y < y1):
        return
    rows, nodes = [], []
    for n in view.nodes:
        if not drawn_node(st, n):
            continue
        (x, y), (w, h) = _where(st, n.id)
        nodes.append((n.id, n.label, (x, y, x + w, y + h)))
        if is_open(st, n.id):
            half = port_row() / 2
            for p in n.ports:
                xy = st["pin_xy"].get(p.pins[0]) if p.param is not None and p.pins else None
                if xy is not None and p.direction == graphmodel.IN:
                    rows.append((p.param, n.id, (x, xy[1] - half, x + w, xy[1] + half)))
    box = ui_ribbon.over_canvas(panel, (at.x, at.y), rows, nodes)
    if box is not None:
        imgui.get_window_draw_list().add_rect(imgui.ImVec2(*box[:2]), imgui.ImVec2(*box[2:]),
                                              ui.u32(ui.TEXT), 6.0, 2.0)


def _node_boxes(st: dict, view: graphmodel.View) -> list[ui_graph_layout.Box]:
    """Every drawn node's box this frame, in canvas units."""
    out = []
    for n in view.nodes:
        if drawn_node(st, n):
            k = ed.NodeId(_id(st, "n:" + n.id))
            p, sz = ed.get_node_position(k), ed.get_node_size(k)
            out.append((p.x, p.y, p.x + sz.x, p.y + sz.y))
    return out


# ---- how much of a node is drawn ----
#
# A node drawn whole leaves a note of its size and where its pins and its
# picture sat (`Sketch`). While its words are too small to read (`far`), or
# it is off the canvas, it is drawn from that note: the same node, of the
# same size, with the same pins at the same places — so every cable, the
# layout, a fit and a region read what they would have — and nothing else
# but its title and its picture. A node with no note of what it is now
# (a new view, expanded, a group folded) is drawn whole that frame.

FAR_PX = 6.0            # body text under this many screen px: zoomed out
NEAR_PX = 6.6           # …and at this many or more: whole again
TITLE_PX = 3.0          # a title under this many screen px is left out (an error's never)


@dataclasses.dataclass
class Sketch:
    """What a node drawn whole was: `key` (`_sketch_key`), its size, and
    from its top left its picture's corner and the pins a cable can end on
    (its patched ports' and its two stubs), and `head`, how deep its title
    band ran."""

    key: tuple
    size: tuple[float, float] = (0.0, 0.0)
    head: float = 0.0
    thumb: tuple[float, float] | None = None
    pins: list = dataclasses.field(default_factory=list)


def is_far(was: bool, zoom: float, text: float, held: bool = False) -> bool:
    """Are the canvas's words (`text` units tall, `zoom` canvas units a
    screen px) too small to read? `was` holds between `NEAR_PX` and
    `FAR_PX`, and while `held` (a press: a drag never loses its pin)."""
    if held:
        return was
    return text / max(zoom, 1e-3) < (NEAR_PX if was else FAR_PX)


def own_sketches(st: dict) -> None:
    """Throw away the kept sketches when another `Sketch` made them — this
    module reloaded under them (`hotreload`), while the state they sit in
    lives on the panel and does not. A dataclass's fields are the ones its
    own class had, so a sketch from before the reload answers to the shape
    this module had then, and is not one to read."""
    kind = st.get("sketch_kind")
    st["sketch_kind"] = Sketch
    if kind is not None and kind is not Sketch:
        st["sketches"] = {}


def _set_detail(st: dict, view: graphmodel.View) -> None:
    st["far"] = is_far(st.get("far", False), st["zoom"], imgui.get_font_size(),
                       imgui.is_mouse_down(0))
    st["fold_key"] = frozenset(st["unfolded"])
    st["lit"] = lit_pins(*_wiring(st, view), st=st)
    own_sketches(st)
    if st.get("sketch_view") is not view or "wired" not in st:     # its nodes and ports are other objects
        st["sketch_view"], st["sketches"] = view, {}
        # a pin a cable ends on: `VPort.patched` is the row's, any of its pins
        st["wired"] = {e for c in view.cables for e in (c.src_port, c.dst_port)}
        st["wired"].update(p.id for c in view.clusters for p in c.ports)


def _sketch_key(st: dict, n: graphmodel.VNode) -> tuple:
    """What a node's size and its pins' places follow from, beside the view."""
    return (n.id in st["open"], st["fold_key"],
            n.grey, n.faint, n.off, n.unfed, bool(getattr(n.ref, "said", "")),
            imgui.get_font_size())


def _node_shown(st: dict, n: graphmodel.VNode, drawn: set[str]) -> None:
    """Node `n`, whole — or, zoomed out or off the canvas, from its `Sketch`."""
    key = _sketch_key(st, n)
    sk = st["sketches"].get(n.id)
    k = ed.NodeId(_id(st, "n:" + n.id))
    if sk is not None and sk.key == key:
        p = ed.get_node_position(k)
        seen = on_screen(st["seen_rect"], (p.x, p.y), sk.size)
        if st["far"] or not seen:
            _node_sketch(st, n, sk, drawn, seen)
            return
        _node(st, n, drawn)
        return
    sk = st["rec"] = Sketch(key)
    try:
        _node(st, n, drawn)
    finally:
        st["rec"] = None
    p, size = ed.get_node_position(k), ed.get_node_size(k)
    sk.size = (size.x, size.y)
    sk.pins = [((x - p.x, y - p.y), *rest) for (x, y), *rest in sk.pins]
    if sk.thumb is not None:
        sk.thumb = (sk.thumb[0] - p.x, sk.thumb[1] - p.y)
    st["sketches"][n.id] = sk


def _node_sketch(st: dict, n: graphmodel.VNode, sk: Sketch, drawn: set[str], seen: bool) -> None:
    """Node `n` from its `Sketch`: its pins, its title band, and while on
    the canvas (`seen`) its title and its picture — an error's red title and
    a mask's refusal (SM3) with them. The band is what a node far from the
    eye is read by, so it is drawn whether or not the words are."""
    pad = ed.get_style().node_padding           # (left, top, right, bottom)
    ed.begin_node(ed.NodeId(_id(st, "n:" + n.id)))
    at = imgui.get_cursor_screen_pos()
    x, y = at.x - pad.x, at.y - pad.y
    imgui.dummy(imgui.ImVec2(sk.size[0] - pad.x - pad.z, sk.size[1] - pad.y - pad.w))
    for (dx, dy), pin, kind, port, stub, room, grow in sk.pins:
        imgui.set_cursor_screen_pos(imgui.ImVec2(x + dx, y + dy))
        _pin(st, pin, kind, port, stub, drawn, room=room, grow=grow)
    if seen:
        err = st.get("errors", {}).get(n.id)
        if err or imgui.get_font_size() / st["zoom"] >= TITLE_PX:
            col = ui.WARN if err else ui.FAINT if n.grey or not n.up or n.faint or n.off else ui.TEXT
            _at_chev, room, fits = head_x()
            imgui.get_window_draw_list().add_text(
                imgui.ImVec2(at.x + room, at.y), ui.u32(col), ui.fit_text(n.label, fits))
        if sk.thumb is not None:
            imgui.set_cursor_screen_pos(imgui.ImVec2(x + sk.thumb[0], y + sk.thumb[1]))
            _thumb(st, n, last=collapsed(st, n.id))
    ed.end_node()
    _head_band(st, n.id, sk.head, head_tint(st, n))


# past the node's content, its padding and a little over: under the pointer
HOT_PAD = 14.0


def _note_hot(st: dict) -> None:
    """What `hot` reads, once a frame, inside the editor: the pointer (canvas
    units), the selected nodes, whether the keys or a pad are moving imgui's
    focus, and the nodes a mouse button went down on (`hot_held`)."""
    m = imgui.get_mouse_pos()
    st["hot_at"] = (m.x, m.y)
    st["hot_selected"] = set(selected_ids(st))
    st["hot_nav"] = imgui.get_io().nav_visible
    if "hot_held" not in st or not imgui.is_mouse_down(0):     # (none: a panel's first frame)
        st["hot_held"] = set()


def hot(st: dict, nid: str) -> bool:
    """Are node `nid`'s widgets (its chevron, its sections' folds)
    drawn as widgets this frame? Asked right after `begin_node`: the pointer
    is over it (by this frame's pointer, so a press the frame the pointer
    arrives lands), it is selected, the mouse went down on it and is still
    down (a button being pressed is not taken away), or the keys or a pad
    are moving the focus (every node's, so it can get to them)."""
    if st["hot_nav"] or nid in st["hot_selected"] or nid in st["hot_held"]:
        return True
    (mx, my), p = st["hot_at"], imgui.get_cursor_screen_pos()
    if not (p.x - HOT_PAD <= mx <= p.x + NODE_W + HOT_PAD and my >= p.y - HOT_PAD):
        return False
    # (its size as last drawn; a button's row is in it whatever it grows to)
    if my > p.y + ed.get_node_size(ed.NodeId(_id(st, "n:" + nid))).y + HOT_PAD:
        return False
    if imgui.is_mouse_clicked(0):
        st["hot_held"].add(nid)
    return True


# ------------------------------------------------------------- title row
#
# Every node wears a title row of its own: the chevron that opens and
# shuts it, then its words, between its two stubs, over a band tinted by
# what kind of thing the node is (`node_hue`) — so a
# glance says what a node is before a word is read. An
# error's band is WARN, a grey, down or unreached node's is quiet. The band
# is drawn on the node's background layer after `end_node`, which is where
# the node's real width is known; it lies over the node's ground and under
# its words.

# The row is laid out on one grid, in the node's own content units, so
# nothing depends on a widget's own padding: the stubs take `PIN` at each
# edge, the chevron `CHEV` a gap in from the left stub, the words a gap in
# from the chevron. Everything is centred on the row's middle, whatever
# its own height.
CHEV = 16.0                 # the chevron's box
CHEV_PEN = 1.6              # …its stroke, as thick as a pin's edge
HEAD_ON = 0.55              # a band's alpha
HEAD_OFF = 0.20             # …while the node is grey, down or reaches nothing
HEAD_RULE = imgui.ImVec4(0, 0, 0, 0.35)      # the hairline under a band
SHUT_ICON, OPEN_ICON = "chevron_right", "chevron_down"
# the mark on the title of a node outside the patch (`VNode.outside`),
# right-justified before the out stub: the band's own hue, lifted towards
# white just enough to read on it
OUTSIDE_ICON = "lock"
MARK = 12.0                 # its box
MARK_PEN = 1.4              # …its stroke
MARK_LIFT = 0.45            # how far from the band's hue towards white
MARK_ALPHA = 0.85
OUTSIDE_TIP = ("Outside the patch: the meta controller has this whatever patch is loaded. "
               "A patch wires to it and never holds it, so Delete only cuts its wires or "
               "takes it off the canvas — except an audio interface or an analyzer, which "
               "Delete (after asking) removes from the meta controller, for every patch.")
SHUT_GLYPH, OPEN_GLYPH = "\u25b8", "\u25be"      # …off the kit

# a band's colour by what its node is. Red and orange are the error's and
# the brand's, so no kind takes one
CONTROL_HUE = (0.90, 0.72, 0.30)     # what a hand moves: a device, a source
AUDIO_HUE = (0.36, 0.78, 0.46)       # an analyzer's device node
MOD_HUE = (0.62, 0.50, 0.92)         # what moves a param by itself
MEDIA_HUE = (0.34, 0.62, 0.96)       # what brings a picture in
WORLD_HUE = (0.28, 0.76, 0.80)       # what is drawn in the world, and what draws it
EFFECT_HUE = (0.84, 0.46, 0.80)      # what works on a picture
OUTPUT_HUE = (0.56, 0.62, 0.74)
PARAMS_HUE = (0.50, 0.50, 0.54)      # a node of loose params
KIND_HUE: dict[str, tuple[float, float, float]] = {
    "device": CONTROL_HUE, "source": CONTROL_HUE,
    "lfo": MOD_HUE, "env": MOD_HUE, "seq": MOD_HUE, "modifier": MOD_HUE, "macro": MOD_HUE,
    "channel": MEDIA_HUE, "output": OUTPUT_HUE, "group": PARAMS_HUE,
}
# a render node's, by its class or a base of it; one no row names is an
# effect's (it works on a picture)
RENDER_HUE: dict[str, tuple[float, float, float]] = {
    "Shape": WORLD_HUE, "Hands": WORLD_HUE, "HandsGuide": WORLD_HUE,
    "PointCloud": WORLD_HUE, "Scene": WORLD_HUE, "CameraNode": WORLD_HUE,
    "Instances": WORLD_HUE,
    "MediaNode": MEDIA_HUE, "PatternNode": MEDIA_HUE, "SwitchNode": MEDIA_HUE,
    "Delay": MEDIA_HUE,
    "Output": OUTPUT_HUE, "GroundNode": OUTPUT_HUE, "Canvas": OUTPUT_HUE,
}
# a group's own: no node kind's hue, so a group is told from a node by its
# colour before its mark (`GROUP_ICON`) or its outline is read
GROUP_HUE = (0.78, 0.90, 0.36)


def head_x() -> tuple[float, float, float]:
    """A title row's grid, in the node's content units: where the chevron
    starts, where the words start, and how wide the words may be before
    they run into the out stub."""
    gap = imgui.get_style().item_spacing.x
    chev = PIN + gap
    words = chev + CHEV + gap
    return chev, words, NODE_W - PIN - gap - words


def head_row() -> float:
    """A title row's height: the tallest of what sits on it."""
    return max(PIN, CHEV, imgui.get_font_size())


def port_row() -> float:
    """A port row's height: a pin or its name, whichever is taller."""
    return max(PIN, imgui.get_font_size())


def _mid(y0: float, row: float, tall: float) -> None:
    """Put the cursor on the row of height `row` that starts at `y0`
    (content units) so an item `tall` units high comes out centred on it.
    imgui stacks a row's items by their tops; a node's pins, chevron and
    words are each a different height, so every one of them says where its
    middle goes instead."""
    imgui.set_cursor_pos_y(y0 + round((row - tall) / 2))


def _chevron(shut: bool, live: bool) -> bool:
    """A title row's chevron: Lucide's, stroked bare into a `CHEV` square —
    no chip, no frame — quiet until the pointer is on it. True on a click.
    Off a hovered node (`hot`) it is drawn without a widget, so it still
    reads and still holds its place, but nothing of it can be pressed."""
    p = imgui.get_cursor_screen_pos()
    hit = hover = False
    if live:
        hit = imgui.invisible_button("chevron", imgui.ImVec2(CHEV, CHEV))
        hover = imgui.is_item_hovered()
    else:
        imgui.dummy(imgui.ImVec2(CHEV, CHEV))
    col = ui.TEXT if hover else ui.DIM
    dl = imgui.get_window_draw_list()
    if ui_kit.ready():
        d = ui_kit.mod("draw")
        d.icon_centred(dl, SHUT_ICON if shut else OPEN_ICON, p.x + CHEV / 2, p.y + CHEV / 2,
                       CHEV, (col.x, col.y, col.z, col.w), width=CHEV_PEN * d.ICON_BOX / CHEV)
    else:
        g = SHUT_GLYPH if shut else OPEN_GLYPH
        sz = imgui.calc_text_size(g)
        dl.add_text(imgui.ImVec2(round(p.x + (CHEV - sz.x) / 2), round(p.y + (CHEV - sz.y) / 2)),
                    ui.u32(col), g)
    return hit


def mark_tint(band: imgui.ImVec4) -> tuple[float, float, float, float]:
    """The outside mark's colour on a title band of colour `band`: the
    band's hue lifted towards white (`MARK_LIFT`), as quiet as the band is."""
    r, g, b = (c + (1.0 - c) * MARK_LIFT for c in (band.x, band.y, band.z))
    return (r, g, b, MARK_ALPHA * min(band.w / HEAD_ON, 1.0))


def _outside_mark(st: dict, n: graphmodel.VNode) -> None:
    """The outside mark, at the cursor: a `MARK` square, its tip on hover."""
    p = imgui.get_cursor_screen_pos()
    imgui.dummy(imgui.ImVec2(MARK, MARK))
    if imgui.is_item_hovered():
        ed.suspend()
        ui.tooltip(OUTSIDE_TIP)
        ed.resume()
    if ui_kit.ready():
        d = ui_kit.mod("draw")
        d.icon_centred(imgui.get_window_draw_list(), OUTSIDE_ICON, p.x + MARK / 2,
                       p.y + MARK / 2, MARK, mark_tint(head_tint(st, n)),
                       width=MARK_PEN * d.ICON_BOX / MARK)


# An expanded node's sections are accordions: a header row — a chevron and
# the section's name and port count — over a band of its own, and the
# section's port rows under it over another, both the node's full width, so
# where a section starts and ends and what is in it are read off the bands.
SECTION_HEAD = imgui.ImVec4(1.0, 1.0, 1.0, 0.09)     # a header's band, over the node's ground
SECTION_BODY = imgui.ImVec4(0.0, 0.0, 0.0, 0.30)     # …and its rows' band


def _section_head(group: str, words: str, folded: bool, live: bool) -> bool:
    """A section's header row: Lucide's chevron (right while folded, down
    while open) and its words, the whole row one button while the node is
    `hot`; off it, drawn the same with nothing to press. True on a click."""
    p, row = imgui.get_cursor_screen_pos(), port_row()
    hit = hover = False
    if live:
        hit = imgui.invisible_button(f"section##{group}", imgui.ImVec2(NODE_W, row))
        hover = imgui.is_item_hovered()
    else:
        imgui.dummy(imgui.ImVec2(NODE_W, row))
    col = ui.TEXT if hover else ui.DIM
    dl = imgui.get_window_draw_list()
    box = min(CHEV, row)
    if ui_kit.ready():
        d = ui_kit.mod("draw")
        d.icon_centred(dl, SHUT_ICON if folded else OPEN_ICON, p.x + box / 2, p.y + row / 2,
                       box, (col.x, col.y, col.z, col.w), width=CHEV_PEN * d.ICON_BOX / box)
    else:
        g = SHUT_GLYPH if folded else OPEN_GLYPH
        sz = imgui.calc_text_size(g)
        dl.add_text(imgui.ImVec2(round(p.x + (box - sz.x) / 2), round(p.y + (row - sz.y) / 2)),
                    ui.u32(col), g)
    at = box + imgui.get_style().item_spacing.x
    dl.add_text(imgui.ImVec2(round(p.x + at), round(p.y + (row - imgui.get_font_size()) / 2)),
                ui.u32(col), ui.fit_text(words, NODE_W - at))
    return hit


def _section_bands(st: dict, nid: str, bands: list[tuple[float, bool | None]]) -> None:
    """The bands behind an expanded node's sections, on its background
    layer after `end_node` (where its width is known): `bands` is every row
    from the first header down — its top, and True for a header, False for
    a section's port row, None for a row in no section (no band). Each band
    runs edge to edge inside the node's border and from its row's top to the
    next row's; the last row's runs to the node's foot, rounded like it."""
    k = ed.NodeId(_id(st, "n:" + nid))
    p, sz = ed.get_node_position(k), ed.get_node_size(k)
    if sz.x <= 0:
        return
    dl = ed.get_node_background_draw_list(k)
    style = ed.get_style()
    edge = style.node_border_width
    half = imgui.get_style().item_spacing.y / 2
    x0, x1, foot = p.x + edge, p.x + sz.x - edge, p.y + sz.y - edge
    for i, (y, head) in enumerate(bands):
        if head is None:
            continue
        last = i == len(bands) - 1
        y1 = foot if last else bands[i + 1][0] - half
        dl.add_rect_filled(imgui.ImVec2(x0, y - half), imgui.ImVec2(x1, y1),
                           ui.u32(SECTION_HEAD if head else SECTION_BODY),
                           max(style.node_rounding - edge, 0.0) if last else 0.0,
                           int(imgui.ImDrawFlags_.round_corners_bottom) if last else 0)


def node_hue(n: graphmodel.VNode) -> tuple[float, float, float]:
    """The hue that says what node `n` is (`KIND_HUE`; a render node's by
    its class, `RENDER_HUE`; an analyzer's device node `AUDIO_HUE`). Pure: no imgui."""
    if n.kind == "device" and getattr(n.ref, "kind", "") == "analyzer":
        return AUDIO_HUE
    if n.kind in graphmodel.FRAME_VKINDS and n.ref is not None:
        for cls in graphmodel.class_names(n.ref):
            if cls in RENDER_HUE:
                return RENDER_HUE[cls]
        return EFFECT_HUE
    return KIND_HUE.get(n.kind, PARAMS_HUE)


def head_tint(st: dict, n: graphmodel.VNode) -> imgui.ImVec4:
    """Node `n`'s title band: its kind's hue (`node_hue`), WARN while it holds a compile
    error, and quiet while it is grey, down, switched off or reaches nothing."""
    err = bool(st.get("errors", {}).get(n.id))
    rgb = (ui.WARN.x, ui.WARN.y, ui.WARN.z) if err else node_hue(n)
    quiet = not err and (n.grey or not n.up or n.faint or n.off)
    return imgui.ImVec4(rgb[0], rgb[1], rgb[2], HEAD_OFF if quiet else HEAD_ON)


def _head_band(st: dict, nid: str, deep: float, col: imgui.ImVec4) -> None:
    """The band behind node `nid`'s title row, `deep` units down from the
    node's top: its full width, rounded at the top like the node and ruled
    off under. Nothing on a node with no size yet (its first frame)."""
    if deep <= 0:
        return
    k = ed.NodeId(_id(st, "n:" + nid))
    p, sz = ed.get_node_position(k), ed.get_node_size(k)
    if sz.x <= 0:
        return
    dl = ed.get_node_background_draw_list(k)
    style = ed.get_style()
    edge = style.node_border_width                  # inside the border, never over it
    foot = p.y + deep
    dl.add_rect_filled(imgui.ImVec2(p.x + edge, p.y + edge),
                       imgui.ImVec2(p.x + sz.x - edge, foot), ui.u32(col),
                       max(style.node_rounding - edge, 0.0),
                       int(imgui.ImDrawFlags_.round_corners_top))
    dl.add_line(imgui.ImVec2(p.x + edge, foot), imgui.ImVec2(p.x + sz.x - edge, foot),
                ui.u32(HEAD_RULE), 1.0)


def _node_head(st: dict, n: graphmodel.VNode, live: bool, shut: bool,
               has_in: bool, has_out: bool, drawn: set[str]) -> float:
    """Node `n`'s title row — [in stub] [chevron] label [outside mark]
    [out stub], each centred on the row — and how deep its band runs from
    the node's top.
    The band keeps the node's own top padding under the row as well as over
    it, so the title sits in the middle of its own air."""
    pad, gap = ed.get_style().node_padding.y, imgui.get_style().item_spacing.y
    top = imgui.get_cursor_screen_pos().y - pad
    at_chev, at_words, room = head_x()
    y0 = imgui.get_cursor_pos_y()
    _mid(y0, head_row(), PIN)
    if has_in:
        _stub(st, graphmodel.stub_in(n.id), ed.PinKind.input, drawn)
    else:
        imgui.dummy(imgui.ImVec2(PIN, PIN))     # the stub's room: every title lines up
    imgui.same_line(at_chev)
    _mid(y0, head_row(), CHEV)
    if _chevron(shut, live):
        toggle_open(st, n.id)
    if live and imgui.is_item_hovered():
        ed.suspend()
        ui.tooltip((SHOW_ANALYZERS_TIP if shut else FOLD_ANALYZERS_TIP) if n.children
                   else EXPAND_TIP if shut else COLLAPSE_TIP)
        ed.resume()
    imgui.same_line(at_words)
    _mid(y0, head_row(), imgui.get_font_size())
    # a desk layer that is down reads like a lost device: faint;
    # so does a node that reaches nothing and an effect switched off; a
    # compile error is red
    err = st.get("errors", {}).get(n.id)
    imgui.push_style_color(imgui.Col_.text, ui.WARN if err else ui.FAINT if (
        n.grey or not n.up or n.faint or n.off) else ui.TEXT)
    marked = n.outside
    mark_gap = imgui.get_style().item_spacing.x
    imgui.text(ui.fit_text(n.label, room - (MARK + mark_gap if marked else 0.0)))
    imgui.pop_style_color()
    if marked:
        imgui.same_line(NODE_W - PIN - mark_gap - MARK)
        _mid(y0, head_row(), MARK)
        _outside_mark(st, n)
    if has_out:
        imgui.same_line(NODE_W - PIN)
        _mid(y0, head_row(), PIN)
        _stub(st, graphmodel.stub_out(n.id), ed.PinKind.output, drawn)
    foot = imgui.get_cursor_screen_pos().y - gap + pad
    imgui.dummy(imgui.ImVec2(1.0, max(pad - gap, 0.0)))     # what is left of the air under the row
    return foot - top


def _node(st: dict, n: graphmodel.VNode, drawn: set[str]) -> None:
    ed.begin_node(ed.NodeId(_id(st, "n:" + n.id)))
    imgui.push_id(n.id)
    live = hot(st, n.id)
    shut = collapsed(st, n.id)
    has_in = any(p.direction == graphmodel.IN for p in n.ports)
    # (an interface's outlets are rows, not a stub's: its cables end at them)
    has_out = not n.children and any(p.direction == graphmodel.OUT for p in n.ports)
    deep = _node_head(st, n, live, shut, has_in, has_out, drawn)
    # every row from the first header down: its top, and what it is (`_section_bands`)
    bands: list[tuple[float, bool | None]] = []
    if n.thumb is not None:                     # collapsed or not
        _thumb(st, n, last=shut)
    if n.children:                              # an interface: its channels, then its outlets
        for line in graphmodel.summary(n):
            imgui.text_disabled(ui.fit_text(line, NODE_W))
        for port in n.ports:
            _port(st, port, drawn)
    elif shut:                                  # its title and at most five lines
        # (a picture node's lines are its hover's)
        for line in (graphmodel.summary(n) if n.thumb is None else ()):
            imgui.text_disabled(ui.fit_text(line, NODE_W))
    else:
        ports = shown(st, n)
        group = ""
        heads = graphmodel.sections(n)
        for port in (graphmodel.by_section(n) if heads else ports):
            if port.group != group:
                group = port.group
                if group in heads:
                    folded = (n.id, group) not in st["unfolded"]
                    count = sum(1 for p in n.ports if p.group == group)
                    bands.append((imgui.get_cursor_screen_pos().y, True))
                    if _section_head(group, f"{group_title(group)} ({count})", folded, live):
                        st["unfolded"] ^= {(n.id, group)}
            if port not in ports:
                continue
            if group in heads:
                bands.append((imgui.get_cursor_screen_pos().y, False))
            elif bands:
                bands.append((imgui.get_cursor_screen_pos().y, None))    # a row in no section
            _port(st, port, drawn)
    imgui.dummy(imgui.ImVec2(NODE_W, 0))
    imgui.pop_id()
    ed.end_node()
    if not shut and bands:
        _section_bands(st, n.id, bands)
    if st.get("rec") is not None:               # `_node_shown`
        st["rec"].head = deep
    _head_band(st, n.id, deep, head_tint(st, n))


# ---------------------------------------------------------------- groups
#
# A group of the loaded patch (`graphmodel.VGroup`, the loadable patch's `groups`)
# looks like no node: its own hue (`GROUP_HUE`) and its mark (`GROUP_ICON`)
# on its title, open or folded.
# It is drawn as one node while it is folded (`_group_node`: its title row,
# its picture pins, a row per boundary param with its cable, its status —
# what it waits for — and its last picture outlet's thumbnail, outlined in
# its hue over a stack of cards, `_stack`); its
# members are left off the canvas (`hidden_ids`) and so is every cable with
# both ends inside — the one place a cable is folded away.
# Open, its members are drawn inside a framed region
# (`_region`) whose title (`_region_title`: its chevron, mark and name) drags every
# member by the same delta (one undo step); a member dragged out of the
# region leaves the group. The region's corner is the folded node's, and
# opening or folding moves the rest of the canvas to make or give back its
# room (`_regroup`). Right-click with nodes selected → Group; a
# group's menu → Open / Fold, Rename…, Ungroup; each a group verb of the
# control API, one undo step (`_group_ask`). A group's place and its region
# are this panel's layout, no verb. What it waits for, its boundary in
# words and a spawn's open pins are read by value (`PanelClient.group`).

GROUP_TINT = imgui.ImVec4(*GROUP_HUE, 0.05)          # an open group's region, under its nodes
GROUP_EDGE = imgui.ImVec4(*GROUP_HUE, 0.60)          # …its outline, and a folded group's
GROUP_TITLE = imgui.ImVec4(*GROUP_HUE, 0.26)         # its title bar
GROUP_COUNT = imgui.ImVec4(*GROUP_HUE, 0.75)         # how many nodes it holds, on the bar
GROUP_BAR = graphmodel.GROUP_BAR                     # the title bar's height, canvas units
GROUP_ROUND = 8.0                                    # a region's corners
GROUP_PEN = 1.5                                      # a region's outline
GROUP_ICON = "boxes"                                 # a group's mark, on its title
# a folded group is a stack: the edges of `STACK` cards show under its node,
# each `STACK_STEP` lower and narrower than the one over it
STACK = 2
STACK_STEP = 5.0
REGION = "region:"                                   # an open group's title node: region:group.1
OPEN_GROUP_TIP = ("Open this group in place: its nodes inside its frame, every cable drawn; "
                  "the canvas makes room")
FOLD_GROUP_TIP = ("Fold this group: one node, its inside cables folded away until it is "
                  "opened again; the canvas closes up behind it")
REGION_TIP = "Drag the title to move every node of the group; drag a node out to take it out"


def region_id(gid: str) -> str:
    """An open group's title node on the canvas."""
    return f"{REGION}{gid}"


META_GROUP_UPDATE_TIP = ("Write its analyzers into its patch as they run now, tuning "
                         "included; with the patch's group on this canvas, that too")
META_GROUP_DELETE_TIP = ("Take its analyzers out of the meta controller; with the patch's "
                         "group on this canvas, its nodes too, one undo step")


def group_at(view: graphmodel.View, name: str):
    """The group a canvas node name stands for — a folded group's node
    (``group.1``) or an open one's title (``region:group.1``) — or None."""
    return view.group(name.removeprefix(REGION))




def _group_ask(panel, cmd: Command) -> ui_client.Asked:
    """Group verb `cmd` queued (`PanelClient.ask`) under the graph epoch the
    page drew; what comes of it: (its refusal in the engine's words, or
    None; what it landed: the reply's result)."""
    client = ui_client.of(panel)
    if client is None:
        return ui_client.Asked.now((None, {}))
    view = _state(panel).get("view")

    def heard(reply) -> tuple[str | None, dict]:
        if not reply.ok:
            return (reply.refusal.words if reply.refusal is not None else ""), {}
        return None, reply.results[0]
    return client.ask(cmd, epoch=getattr(view, "epoch", None), heard=heard)




def _group_landed(panel, cmd: Command) -> ui_client.Asked:
    """`cmd` queued (`_group_ask`), heard: a refusal, or what it left out, on
    the status line's warning; what landed on its line. Comes to the refusal."""
    def heard(answer: tuple[str | None, dict]) -> str | None:
        why, got = answer
        st = _state(panel)
        _note(st, why or got.get("refused") or None)
        if why is None and got.get("said"):
            st["said"] = got["said"]
        return why
    return _group_ask(panel, cmd).then(heard)


def group_nodes(panel, ids) -> ui_client.Asked:
    """Group: canvas ids `ids` made one group, folded — what
    group's rule leaves out said on the status line ("output.all is the meta controller's
    window; left out"). Comes to the new group's id, or None."""
    def heard(answer: tuple[str | None, dict]) -> str | None:
        why, got = answer
        st = _state(panel)
        _note(st, why or got.get("refused") or None)
        if why is None:
            st["said"] = got.get("said", "")
        return got.get("group")
    return _group_ask(panel, Command("group", "", {"nodes": list(ids)})).then(heard)


def ungroup(panel, gid: str) -> ui_client.Asked:
    """Ungroup: the group's entry gone, every node and cable where it was."""
    return _group_landed(panel, Command("ungroup", gid))


def delete_group(panel, gid: str) -> ui_client.Asked:
    """Delete group: every member node deleted, the group with them, one undo
    step (`Edit.delete_group`)."""
    return _group_landed(panel, Command("delete_group", gid))


def rename_group(panel, gid: str, name: str) -> ui_client.Asked:
    return _group_landed(panel, Command("rename_group", gid, {"name": name}))


def set_open(panel, gid: str, on: bool) -> ui_client.Asked:
    """Open (`+`) or Fold (`-`) a group: the loadable patch's, one undo step."""
    return _group_landed(panel, Command("open_group", gid, {"on": bool(on)}))


def leave_group(panel, gid: str, nid: str) -> ui_client.Asked:
    return leave_groups(panel, [(gid, nid)])


def leave_groups(panel, moves) -> ui_client.Asked:
    """Members dropped out of their regions together — ``(group id, node
    id)`` each — one undo step (the ``leave`` verb)."""
    return _group_landed(panel, Command("leave", "", {"moves": [[g, n] for g, n in moves]}))


def selected_ids(st: dict) -> list[str]:
    """The canvas ids of the selected nodes (a folded group's node as its
    id), in selection order — what **Group** groups. An open group's title
    is left out: a box-select across an open region
    takes its title with its members, and the group is not what was meant
    ("group.1 is a group: … left out" was noise)."""
    if st.get("editor") is None:
        return []
    out = []
    for nk in ed.get_selected_nodes():
        name = st["names"].get(nk.id(), "")[2:]
        if name and not name.startswith(REGION):
            out.append(name)
    return list(dict.fromkeys(out))


def group_info(panel, gid: str) -> dict:
    """Group `gid` read by value (`PanelClient.group`, once a frame): what it
    waits for, its boundary in words, the rows a spawn kept, a spawn's renames
    and open pins; empty for no such group."""
    client = ui_client.of(panel)
    return (client.group(gid) if client is not None else None) or {}


def group_status(panel, g) -> str:
    """A group node's status line: what its members' rows wait for —
    "waits for apc40 (lost): K1" — "" when every device is there, or with
    no device registry."""
    return group_info(panel, g.id).get("waits", "")


def group_tip(panel, view: graphmodel.View, g) -> str:
    """Hovering a group's node: its name, its nodes, its provenance, its
    boundary in words, what it waits for, and how to open it."""
    info = group_info(panel, g.id)
    names = [m.label for m in g.members]
    more = len(names) - 6
    lines = [g.name, f"{len(names)} node{'s' if len(names) != 1 else ''}: "
             + ", ".join(names[:6]) + (f", + {more} more" if more > 0 else "")]
    if g.patch:
        lines.append(f"from patch {g.patch}")
    renames = info.get("renames") or {}
    if renames:                             # fresh ids are said (this session)
        lines.append("spawned as " + ", ".join(f"{a} → {b}" for a, b in renames.items()))
    lines += (info.get("words") or [])[:graphmodel.TIP_ROWS]
    if info.get("waits"):
        lines.append(info["waits"])
    lines.append("- folds it" if g.open else "+ opens it in place")
    return "\n".join(lines)


def _laid(panel, st: dict, nid: str, maps: tuple | None = None):
    """Where node `nid` sits in layout units: the loadable patch's or the meta controller's
    position as this panel has them (`maps`: `_layouts`, read once by a caller
    asking for many), else where the canvas put it, else its place in the
    layout — or, in hand, where the pointer has it (`_carry`)."""
    pre, show = maps if maps is not None else _layouts(panel)
    for m in ((st.get("carry") or {}).get("at"), pre, show, st.get("sat"), st["auto"][1].nodes if st.get("auto") else None):
        if m and m.get(nid) is not None:
            return m[nid]
    return None


def _size(st: dict, nid: str) -> tuple[float, float]:
    sz = ed.get_node_size(ed.NodeId(_id(st, "n:" + nid)))
    return ((float(sz.x) if sz.x > 0 else NODE_W),
            (float(sz.y) if sz.y > 0 else graphmodel.HEAD_H))


def group_area(st: dict, g, positions, size=None) -> tuple[float, float, float, float] | None:
    """An open group's region on the canvas from its members' `positions`
    (canvas units) and `size(node id)` → (w, h) (as drawn, by default): their
    rect, `graphmodel.GAP` round it and the title bar above."""
    area = graphmodel.region(g.rect(positions, size or (lambda nid: _size(st, nid))))
    if area is None:
        return None
    return (area[0], area[1] - GROUP_BAR, area[2], area[3])


def _place_groups(panel, st: dict, view: graphmodel.View, applied: dict,
                  px: float, py: float) -> None:
    """Each group's node where it belongs this frame (`_place`): a folded
    one at its members' top-left (D4: it has no position of its own), an
    open one's title over its members' region — and, while that title is
    dragged, its members follow it on the canvas (written on the drop:
    `_moved_groups`)."""
    maps = _layouts(panel)
    for g in view.groups:
        laid = {m.id: _laid(panel, st, m.id, maps) for m in g.members}
        laid = {k: v for k, v in laid.items() if v is not None}
        if not laid:
            continue
        if g.open:
            area = group_area(st, g, laid)
            if area is None:
                continue
            nid, target = region_id(g.id), (area[0] + px, area[1] + py)
        else:
            nid = g.id
            target = (min(float(v[0]) for v in laid.values()) + px,
                      min(float(v[1]) for v in laid.values()) + py)
        k = ed.NodeId(_id(st, "n:" + nid))
        if applied.get(nid) != target:
            ed.set_node_position(k, imgui.ImVec2(*target))
            applied[nid] = target
        elif g.open and imgui.is_mouse_down(imgui.MouseButton_.left):
            p = ed.get_node_position(k)
            dx, dy = float(round(p.x)) - target[0], float(round(p.y)) - target[1]
            if dx or dy:                       # the title held and moved: the members follow
                for m in g.members:
                    a = applied.get(m.id)
                    if a is not None:
                        ed.set_node_position(ed.NodeId(_id(st, "n:" + m.id)),
                                             imgui.ImVec2(a[0] + dx, a[1] + dy))


def _regroup(panel, st: dict, view: graphmodel.View) -> None:
    """A group opened or folded since the last frame — by its chevron, its
    menu, an undo — makes or gives back its room
    (`ui_graph_layout.regrouped`): every node it moves is put where it goes,
    on this panel alone — in the map that places it (`_put`), else where the
    canvas has it (`st["sat"]`). A group seen for the first time moves
    nothing."""
    seen = st.get("group_open")
    now = {g.id: g.open for g in view.groups}
    st["group_open"] = now
    flipped = [gid for gid, on in now.items() if seen and gid in seen and seen[gid] != on]
    if not flipped:
        return
    hidden = hidden_ids(st, view) - (
        frozenset(graphmodel.folded(view)) | frozenset(graphmodel.folded_clusters(view)))
    hidden -= frozenset(m.id for g in view.groups if g.id in flipped for m in g.members)

    def lay(on: frozenset[str]) -> dict:
        return ui_graph_layout.layout(
            view, None, st["unfolded"], collapsed=lambda nid: collapsed(st, nid),
            revealed=st.get("revealed", ()), shown=lambda nid: nid not in hidden,
            open_groups=on).nodes

    def tall(nid: str) -> float:
        n = view.node(nid)
        return (ui_graph_layout.height(n, st["unfolded"], collapsed(st, nid))
                if n is not None else graphmodel.HEAD_H)

    for gid in flipped:
        maps = _layouts(panel)
        stored = {**(maps[1] or {}), **(maps[0] or {})}
        at = {n.id: _laid(panel, st, n.id, maps) for n in view.nodes}
        for nid, xy in ui_graph_layout.regrouped(view, gid, at, lay, tall).items():
            n = view.node(nid)
            if nid in stored and n is not None:
                _put(panel, n, xy)
            else:
                st["sat"][nid] = xy


def _moved_groups(panel, st: dict, view: graphmodel.View, applied: dict) -> set[str]:
    """A group's node (folded) or title (open) dropped somewhere new: every
    member moved by the same delta on this panel (`_put`; a group has no
    position of its own). Returns the members it moved (their drop is this
    one, not theirs)."""
    moved: set[str] = set()
    for g in view.groups:
        nid = region_id(g.id) if g.open else g.id
        p = ed.get_node_position(ed.NodeId(_id(st, "n:" + nid)))
        now = (float(round(p.x)), float(round(p.y)))
        was = applied.get(nid)
        if was is None or (round(was[0]), round(was[1])) == now:
            continue
        applied[nid] = now
        dx, dy = now[0] - was[0], now[1] - was[1]
        maps = _layouts(panel)
        for m in g.members:
            xy = _laid(panel, st, m.id, maps)
            if xy is not None:
                _put(panel, m, (float(xy[0]) + dx, float(xy[1]) + dy))
        for m in g.members:
            a = applied.get(m.id)
            if a is not None:
                applied[m.id] = (a[0] + dx, a[1] + dy)
                moved.add(m.id)
    return moved


def _left_group(st: dict, view: graphmodel.View, n: graphmodel.VNode,
                now: tuple[float, float], applied: dict) -> tuple[str, str] | None:
    """Node `n`, an open group's member, dropped at `now` (canvas units):
    when its rect lies wholly outside the region its group had before the
    drag (`graphmodel.leaves`, over `applied`: where each member was), it
    leaves the group — (the group's id, its id) for `Edit.leave_groups`,
    which `_moved` calls once for every leaver of the drop. None when it stays."""
    g = graphmodel.group_of(view, n.id)
    if g is None or not g.open:
        return None
    before = {m.id: applied[m.id] for m in g.members if m.id in applied}
    w, h = _size(st, n.id)
    if not graphmodel.leaves(group_area(st, g, before), (now[0], now[1], now[0] + w, now[1] + h)):
        return None
    return g.id, n.id


def _group_mark(col: imgui.ImVec4) -> None:
    """A group's mark (`GROUP_ICON`), at the cursor: a `CHEV` square."""
    p = imgui.get_cursor_screen_pos()
    imgui.dummy(imgui.ImVec2(CHEV, CHEV))
    if ui_kit.ready():
        d = ui_kit.mod("draw")
        d.icon_centred(imgui.get_window_draw_list(), GROUP_ICON, p.x + CHEV / 2, p.y + CHEV / 2,
                       CHEV, (col.x, col.y, col.z, col.w), width=CHEV_PEN * d.ICON_BOX / CHEV)


def group_count(g) -> str:
    """How many nodes group `g` holds, in words: "5 nodes"."""
    k = len(g.members)
    return f"{k} node{'s' if k != 1 else ''}"


def _region(st: dict, g) -> None:
    """An open group's region: a tinted frame round its members as they sit
    this frame, outlined in the group's hue, its title bar's band on top and
    its node count at the bar's right — on the canvas's own draw list before
    the nodes, so under them."""
    pos = {}
    for m in g.members:
        p = ed.get_node_position(ed.NodeId(_id(st, "n:" + m.id)))
        pos[m.id] = (float(p.x), float(p.y))
    area = group_area(st, g, pos)
    if area is None:
        return
    dl = imgui.get_window_draw_list()
    a, b = imgui.ImVec2(area[0], area[1]), imgui.ImVec2(area[2], area[3])
    dl.add_rect_filled(a, b, ui.u32(GROUP_TINT), GROUP_ROUND)
    dl.add_rect_filled(a, imgui.ImVec2(area[2], area[1] + GROUP_BAR), ui.u32(GROUP_TITLE),
                       GROUP_ROUND, int(imgui.ImDrawFlags_.round_corners_top))
    dl.add_rect(a, b, ui.u32(GROUP_EDGE), GROUP_ROUND, GROUP_PEN)
    words = group_count(g)
    sz = imgui.calc_text_size(words)
    dl.add_text(imgui.ImVec2(round(area[2] - sz.x - 2 * PIN),
                             round(area[1] + (GROUP_BAR - sz.y) / 2)),
                ui.u32(GROUP_COUNT), words)
    st.setdefault("regions", {})[g.id] = area


def _region_title(panel, st: dict, g) -> None:
    """An open group's title: its chevron, its mark and its name, a node of
    its own with no ground (the region is drawn under it), as wide as the
    region — dragged, it moves every member (`_moved_groups`). Its chevron
    sits where the folded node's does, so a group opens and folds under the
    pointer."""
    area = st.get("regions", {}).get(g.id)
    width = max((area[2] - area[0]) if area else NODE_W, NODE_W) - 2 * 8.0
    clear = imgui.ImVec4(0, 0, 0, 0)
    ed.push_style_color(ed.StyleColor.node_bg, clear)
    ed.push_style_color(ed.StyleColor.node_border, clear)
    ed.begin_node(ed.NodeId(_id(st, "n:" + region_id(g.id))))
    imgui.push_id(region_id(g.id))
    at_chev, at_words, _room = head_x()
    y0 = imgui.get_cursor_pos_y()
    # the stubs' column, which a group's title has nothing in: an item of
    # its own, because `same_line` with no item yet on the line would take
    # the row the node drawn before this one left behind, and the title's
    # bounds — where a drag on it starts, and a drag on it moves every
    # member — would reach back to that node
    imgui.dummy(imgui.ImVec2(PIN, PIN))
    imgui.same_line(at_chev)
    _mid(y0, head_row(), CHEV)
    if _chevron(False, True):
        set_open(panel, g.id, False)
    if imgui.is_item_hovered():
        ed.suspend()
        ui.tooltip(FOLD_GROUP_TIP)
        ed.resume()
    imgui.same_line(at_words)
    _mid(y0, head_row(), CHEV)
    _group_mark(imgui.ImVec4(*GROUP_HUE, 1.0))
    at_name = at_words + CHEV + imgui.get_style().item_spacing.x
    imgui.same_line(at_name)
    _mid(y0, head_row(), imgui.get_font_size())
    count = imgui.calc_text_size(group_count(g)).x + 3 * PIN
    imgui.text(ui.fit_text(g.name, width - at_name - count))
    if imgui.is_item_hovered():
        ed.suspend()
        ui.tooltip(REGION_TIP)
        ed.resume()
    imgui.dummy(imgui.ImVec2(width, 0))
    imgui.pop_id()
    ed.end_node()
    ed.pop_style_color(2)


def _stack(st: dict, nid: str) -> None:
    """The cards under a folded group's node (`STACK`): each one's foot
    showing below the one over it, on the node's background layer after
    `end_node`, where its size is known."""
    k = ed.NodeId(_id(st, "n:" + nid))
    p, sz = ed.get_node_position(k), ed.get_node_size(k)
    if sz.x <= 0:
        return
    dl = ed.get_node_background_draw_list(k)
    style = ed.get_style()
    foot = p.y + sz.y
    for i in range(STACK, 0, -1):
        a = imgui.ImVec2(p.x + i * STACK_STEP, foot - style.node_rounding)
        b = imgui.ImVec2(p.x + sz.x - i * STACK_STEP, foot + i * STACK_STEP)
        flags = int(imgui.ImDrawFlags_.round_corners_bottom)
        dl.push_clip_rect(imgui.ImVec2(a.x - 2, foot), imgui.ImVec2(b.x + 2, b.y + 2), True)
        dl.add_rect_filled(a, b, ui.u32(style.color_(ed.StyleColor.node_bg)),
                           style.node_rounding, flags)
        dl.add_rect(a, b, ui.u32(imgui.ImVec4(*GROUP_HUE, GROUP_EDGE.w / (i + 0.5))),
                    style.node_rounding, GROUP_PEN, flags)
        dl.pop_clip_rect()


def _group_node(panel, st: dict, view: graphmodel.View, g, drawn: set[str]) -> None:
    """A folded group: a node like a collapsed render node, outlined in the
    group's hue over a stack of cards (`_stack`) —
    its stubs, its title row (its chevron, its mark, its name), its last
    picture outlet's picture,
    its status (what it waits for), then a row per boundary pin: each
    picture cable in and out, each member lane going out, each member param
    a control row or a crossing route lands on — its cable drawn into it — and
    the rows a spawn's sheet kept for the loadable patch."""
    ed.push_style_color(ed.StyleColor.node_border, GROUP_EDGE)
    ed.begin_node(ed.NodeId(_id(st, "n:" + g.id)))
    imgui.push_id(g.id)
    pad, gap = ed.get_style().node_padding.y, imgui.get_style().item_spacing.y
    top = imgui.get_cursor_screen_pos().y - pad
    at_chev, at_words, room = head_x()
    y0 = imgui.get_cursor_pos_y()
    _mid(y0, head_row(), PIN)
    # (its stubs: where a cable no boundary pin names would end — none, by
    # `attach_groups`; kept so no cable can lose an end)
    _stub(st, graphmodel.stub_in(g.id), ed.PinKind.input, drawn)
    imgui.same_line(at_chev)
    _mid(y0, head_row(), CHEV)
    if _chevron(True, True):
        set_open(panel, g.id, True)
    if imgui.is_item_hovered():
        ed.suspend()
        ui.tooltip(OPEN_GROUP_TIP)
        ed.resume()
    imgui.same_line(at_words)
    _mid(y0, head_row(), CHEV)
    _group_mark(imgui.ImVec4(*GROUP_HUE, 1.0))
    mark = CHEV + imgui.get_style().item_spacing.x
    imgui.same_line(at_words + mark)
    _mid(y0, head_row(), imgui.get_font_size())
    imgui.text(ui.fit_text(g.name, room - mark))
    imgui.same_line(NODE_W - PIN)
    _mid(y0, head_row(), PIN)
    _stub(st, graphmodel.stub_out(g.id), ed.PinKind.output, drawn)
    deep = imgui.get_cursor_screen_pos().y - gap + pad - top
    imgui.dummy(imgui.ImVec2(1.0, max(pad - gap, 0.0)))
    n = graphmodel.group_picture(view, g)
    if n is not None and n.thumb is not None:   # its last picture outlet's
        _thumb(st, n)
    imgui.text_disabled(ui.fit_text(f"group · {group_count(g)}"
                                    + (f" · from {g.patch}" if g.patch else ""), NODE_W))
    info = group_info(panel, g.id)
    if info.get("waits"):
        imgui.text_colored(ui.WARN, ui.fit_text(info["waits"], NODE_W))
    for port in g.ports:
        _port(st, port, drawn)
    for line in info.get("kept") or ():
        imgui.text_disabled(ui.fit_text(line, NODE_W))
    imgui.dummy(imgui.ImVec2(NODE_W, 0))
    imgui.pop_id()
    ed.end_node()
    ed.pop_style_color(1)
    _head_band(st, g.id, deep, GROUP_TITLE)
    _stack(st, g.id)


def _group_side(panel, st: dict, view: graphmodel.View, g) -> None:
    """A selected group's side pane: its name (Enter renames,
    one undo step), its provenance, what it waits for, its nodes as chips
    (a click opens the group and selects that node), its boundary in words,
    the rows kept for the loadable patch, and its patch chips (`_group_chips`)."""
    ui._micro("group")
    names = st.setdefault("group_names", {})
    if names.get(g.id, (None, None))[0] != g.name:
        names[g.id] = (g.name, g.name)
    imgui.set_next_item_width(imgui.get_content_region_avail().x)
    entered, text = ui.input_text("##graph.group.name", names[g.id][1],
                                     imgui.InputTextFlags_.enter_returns_true)
    names[g.id] = (g.name, text)
    if entered:
        rename_group(panel, g.id, text)
    if g.patch:
        imgui.text_disabled(f"from patch {g.patch}")
    info = group_info(panel, g.id)
    if info.get("waits"):
        imgui.text_colored(ui.WARN, info["waits"])
    imgui.text_disabled(("open" if g.open else "folded") + " · right-click it: "
                        + ("Fold" if g.open else "Open") + ", Rename…, Ungroup")
    ui._micro("nodes")
    for i, m in enumerate(g.members):
        if i:
            imgui.same_line()
            if imgui.get_content_region_avail().x < ui.chip_w(m.label):
                imgui.new_line()
        if ui.chip(f"{m.label}##graph.group.{m.id}"):
            if not g.open:
                set_open(panel, g.id, True)
            st["select_node"] = m.id
    if not g.open:
        _group_controls(panel, st, g)
    words = info.get("words") or []
    if words:
        ui._micro("boundary")
        for line in words:
            imgui.text_wrapped(line)
    for line in info.get("kept") or ():
        imgui.text_disabled(line)
    _group_chips(panel, g)


def _group_controls(panel, st: dict, g) -> None:
    """A folded group's members' controls on its side pane, so what it holds
    is played without opening it: a hands node's own block (on, style,
    material, draw: `ui_hands.ghost_node`), a guide's (`ui_hands.guide_node`),
    any other member's
    param rows (`_param_rows`) under its label. A member with no param is
    left to its chip."""
    for m in g.members:
        name = m.id.partition(":")[2] if m.id.startswith("render:") else ""
        rows = side_groups(panel, m)
        if rows and ui_hands.HANDS_NODE.fullmatch(name):
            ui._micro(m.label)
            ui_hands.ghost_node(panel, name)
        elif ui_hands.GUIDE_NODE.fullmatch(name):
            ui._micro(m.label)
            ui_hands.guide_node(panel, name)
        elif rows:
            ui._micro(m.label)
            _param_rows(panel, st, m)


def _group_chips(panel, g) -> None:
    """The group's chips on its side pane — **wire as saved**
    while a spawn's pin is open ("scene → in, out → output.all", one
    press, its result drawn), **save as patch…** and, for a group spawned
    from or saved as one, **update patch** — each opening the name / note
    form (`_patch_form`)."""
    st = _state(panel)
    ports = group_info(panel, g.id).get("open") or []
    if ports:
        ui._micro("open pins")
        if ui.chip("wire as saved##graph.group"):
            wire_as_saved(panel, g.id)
        if imgui.is_item_hovered():
            ui.tooltip(WIRE_AS_SAVED_TIP + "\n" + saved_words(ports))
        _take_over_chip(panel, st, g.id)
    form = st.get("patch_form")
    if form is not None and form[0] == g.id:
        _patch_form(panel, g, form)
        return
    ui._micro("patch")
    if ui.chip("save as patch…##graph.group"):
        open_patch_form(panel, g)
    if imgui.is_item_hovered():
        ui.tooltip(SAVE_PATCH_TIP)
    if g.patch:
        ui.beside(ui.chip_w("update patch##graph.group"))
        if ui.chip("update patch##graph.group"):
            open_patch_form(panel, g, update=True)
        if imgui.is_item_hovered():
            ui.tooltip(f"Write this group over patch {g.patch} (its old text to the trash)")


def take_over_plan(panel, gid: str) -> dict | None:
    """The take-over chip's plan for group `gid` (`PanelClient.take_over`:
    its lines, its tip, the cuts and wires a press hands back), or None for
    no chip. The engine reads it afresh only when the section or the groups
    moved, and checks a press again as it lands."""
    client = ui_client.of(panel)
    return client.take_over(gid) if client is not None else None


def take_over_lines(plan: dict, width: float) -> list[str]:
    """The chip's lines at `width` pixels of text: a cut too wide breaks after
    its arrow, and what is still too wide ends in an ellipsis (the hover has
    all of it)."""
    out: list[str] = []
    for line in plan["lines"]:
        src, arrow, dst = line.partition(" → ")
        parts = ([f"{src} →", dst]
                 if arrow and imgui.calc_text_size(line).x > width else [line])
        out += [ui.fit_text(part, width) for part in parts]
    return out


def _take_over_chip(panel, st: dict, gid: str) -> None:
    """Under **wire as saved**, only while its press would
    refuse a taken port this one could take: the label names what is cut. What
    the press is judged against is what the chip said as the mouse went down."""
    plan = take_over_plan(panel, gid)
    if plan is None:
        return
    width = imgui.get_content_region_avail().x - 2 * ui.CHIP_PAD.x
    # (### : the same control whatever the label says, so a press under a label
    # that moved reaches the refusal instead of doing nothing)
    hit = ui.chip("\n".join(take_over_lines(plan, width)) + "###graph.group.take_over")
    if imgui.is_item_activated():
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        st["take_over_asked"] = (plan, (lo.x, lo.y, hi.x, hi.y))
    if imgui.is_item_hovered():
        ui.tooltip(plan["tip"])
    if hit:
        asked = st.pop("take_over_asked", None)
        take_over(panel, asked[0] if asked is not None else plan)


def _settle_take_over(st: dict) -> None:
    """After the pane each frame: a held take-over chip whose mouse came up with
    no press of it. Over where it was, the chip is no longer there to press (a
    load took its group, or the port came free): refused in words, as any press
    that no longer holds. Anywhere else the person let go of it: nothing."""
    held = st.get("take_over_asked")
    if held is None or imgui.is_mouse_down(0):
        return
    del st["take_over_asked"]
    plan, (x0, y0, x1, y1) = held
    m = imgui.get_mouse_pos()
    if x0 <= m.x <= x1 and y0 <= m.y <= y1:
        st["note"] = plan["stale"]
        st["said"] = ""


# ---------------------------------------------------------------- patches
#
# A group becomes a file (save as patch: `patches.lift` over the loaded
# parts, `Library.save_patch` — that file and nothing else) and a file
# becomes a group in any loadable patch (spawn: the control API's ``spawn``,
# `graphview.spawn_plan` over the live parts, then — when its control rows
# collide with the loadable patch's — the engine's spawn question, drawn by
# `ui_routing`'s modal, else straight on — landed by `graphview.land_spawn`
# through today's doors as one undo step). Nothing
# is attached by itself: every host port is an open pin on the group
# node, unless the patch was put on a cable (splice) or **wire as
# saved** is pressed. The browser is the patch picker: the head's **patches** chip, the cable's **insert ▸ patches…** and the
# canvas's **spawn ▸**; the PRESETS page lists the same, for × and rename
# only (ui_loadable). The control window's only: nothing on the desk.

DROP_COLOUR = imgui.ImVec4(1.0, 0.86, 0.35, 1.0)    # the cable a dragged node would land on
DROP_WIRE = 6.0
SPOT_ALPHA = 0.15       # every other cable while a hot node is dragged (refused, its own)
PATCHES_TIP = ("The patches, by what they take in and give out: a click spawns one at the "
               "canvas's centre, its pins open — nothing wired to this loadable patch")
WIRE_AS_SAVED_TIP = ("Wire each open pin as the patch was saved, where this loadable patch has that "
                     "node and the port is free — the rest said, nothing else touched")
SAVE_PATCH_TIP = ("Save this group as a patch: its nodes, values, wires, rows and the cables "
                  "across its edge — the patch's file, nothing else written")


def saved_words(ports) -> str:
    """The open pins as **wire as saved** would wire them: "scene → in,
    out → output.all.image"."""
    return ", ".join(f"{p.get('was')} → {p.get('id')}" if "to" in p
                     else f"{p.get('id')} → {p.get('was')}" for p in ports)


def patch_list(panel) -> list[dict]:
    """The browser's lines: the library's patches as the client reads them
    (`PanelClient.patches`), each ``{"name", "slug", "title", "note",
    "words", "ports"}`` ("in: picture · out: picture · wants: K1, right hand
    y, analyzer 1"). A patch the library refuses is left out (its words on
    the status line once). Asked every frame the canvas's menu is open or a line
    is dragged, it is read again only when `ui_loadable`'s poll hands over
    another listing; a read refused keeps the last list."""
    from . import ui_loadable
    client = ui_client.of(panel)
    if client is None:
        return []
    st = _state(panel)
    listed = ui_loadable.names(panel, PATCHES)
    held = st.get("patch_list")
    if held is not None and held[0] is listed:
        return held[1]
    got = client.patches()
    out = got if got is not None else (held[1] if held is not None else [])
    st["patch_list"] = (listed, out)
    return out


def view_centre(panel) -> tuple[float, float]:
    """The canvas's centre last drawn, in layout units (a click in the
    browser spawns there): `st["seen_rect"]`'s middle, less the pan."""
    st = _state(panel)
    (x0, y0), (x1, y1) = st.get("seen_rect") or ((0.0, 0.0), (0.0, 0.0))
    px, py = panned(st)
    return (round((x0 + x1) / 2 - px), round((y0 + y1) / 2 - py))


def spawn(panel, slug: str, at=None, splice=None, hand: bool = False) -> ui_client.Asked:
    """Spawn patch `slug`: the control API's ``spawn`` (queued,
    `PanelClient.ask`), its layout placed at `at` (layout units; None: the
    canvas's centre). The engine lands it as one undo step, or, when its
    control rows collide with the loadable patch's or its devices are set up
    differently here, asks the spawn's question first (drawn by
    `ui_routing.modal`, every row the patch's). `splice`: a picture cable it
    was dropped on. `hand`: once landed, its nodes are in hand (`pick_up`:
    the add menu's). Comes to the refusal (said on the status line), or None."""
    st = _state(panel)
    client = ui_client.of(panel)
    if client is None:
        _note(st, graphmodel.NO_LIBRARY)
        return ui_client.Asked.now(graphmodel.NO_LIBRARY)
    at = view_centre(panel) if at is None else (float(at[0]), float(at[1]))
    args: dict = {"at": [at[0], at[1]]}
    if splice is not None:
        args["into"] = list(cable_ends(splice))
    def heard(reply) -> str | None:
        if not reply.ok:
            why = reply.refusal.words if reply.refusal is not None else graphmodel.NO_LIBRARY
            _note(st, why)
            return why
        got = reply.results[0]
        if "question" in got:
            ui_routing.on_answer(panel, got["question"],
                                 lambda choice, res: _spawned(panel, res, hand))
            _note(st, None)
            st["said"] = got.get("said", "")
            return None
        _spawned(panel, got, hand)
        return None
    return client.ask(Command("spawn", slug, args), heard=heard)


def cable_ends(cable) -> tuple[str, str]:
    """A drawn cable's two ends as the edit layer names them: its wire's,
    else its pins."""
    ref = getattr(cable, "ref", None)
    src, dst = getattr(ref, "src", None), getattr(ref, "dst", None)
    if isinstance(src, str) and isinstance(dst, str):     # a wire (`graphmodel.WireRef`)
        return src, dst
    return cable.src_port, cable.dst_port


def _spawned(panel, got: dict, hand: bool) -> None:
    """A spawn landed, cancelled or refused (`got`: the reply's words, its
    nodes, or the refusal): its words on the status line, its nodes in hand."""
    st = _state(panel)
    if "refused" in got:
        _note(st, got["refused"])
        return
    _note(st, None)
    st["said"] = got.get("said", "")
    if hand and got.get("nodes"):
        pick_up(panel, list(got["nodes"]))


def wire_as_saved(panel, gid: str) -> ui_client.Asked:
    """**wire as saved** on group `gid` (the ``wire_saved`` verb): what landed
    on the status line, what was refused as its note. Comes to the refusal,
    or the pins refused while the rest landed."""
    return _group_ask(panel, Command("wire_saved", gid)).then(lambda a: _group_said(panel, *a))


def _group_said(panel, why: str | None, got: dict) -> str | None:
    """A group verb's reply on the status line: what was refused as its note, what
    landed on its line. Returns the refusal, or what it left out."""
    why = why or got.get("refused") or None
    st = _state(panel)
    st["note"] = why or ""
    st["said"] = got.get("said") or ""
    return why


def take_over(panel, asked: dict) -> ui_client.Asked:
    """The take-over chip pressed (the ``take_over`` verb): what landed and
    what was cut on the status line, what stays refused as its note. `asked`
    is the plan the chip showed; one that moved since is refused in the
    engine's words, nothing cut. Comes to the refusal, or None."""
    return _group_ask(panel, Command("take_over", asked["gid"],
                                     {"cuts": asked["cuts"], "wires": asked["wires"]})
                      ).then(lambda a: _group_said(panel, *a))


def save_patch(panel, gid: str, name: str, note: str = "") -> bool:
    """**Save** on the side pane's form: the control API's ``save_patch``,
    landed in the next frame's slot, carrying this panel's positions of the
    group's nodes (`_saved_layout`) and the map they are over: the patch's file
    written and nothing else.
    A meta controller's group (`graphmodel.META_GROUP`) carries its patch's group's.
    Once landed, its words on the status line and the form closed; a refusal
    on the status line, nothing written, the form open. False when it was not sent."""
    from . import ui_loadable
    client = ui_client.of(panel)
    if client is None:
        return False
    st = _state(panel)
    view = view_of(panel)
    pre = view.layouts[0] if view is not None else None
    over = {} if pre is None else {"token": pre.token, "serial": pre.serial}
    cmd = Command("save_patch", gid, {"name": name, "note": note,
                                      "layout": _saved_layout(panel, view, gid), **over})

    def heard(reply) -> None:
        if not reply.ok:
            _note(st, reply.refusal.words if reply.refusal is not None else "")
            return
        _note(st, None)
        st["said"] = reply.results[0].get("said", "")
        st["patch_form"], st["patch_list"] = None, None
        ui_loadable.invalidate(panel, PATCHES)
    epoch = getattr(view, "epoch", None)
    g = next((x for x in getattr(view, "groups", None) or () if x.id == gid), None)
    label = f"save {g.name if g is not None else gid} as patch {name}"
    return client.send_batch(Batch(client.me.id, (cmd,), label, epoch=epoch), heard)


def _saved_layout(panel, view: graphmodel.View | None, gid: str) -> dict:
    """This panel's positions of group `gid`'s nodes, as a save carries them:
    each node's [x, y] on this panel, None where it has none (the tidy lays
    it out); every node of the loaded patch's map where the view has no such
    group."""
    placed = _layouts(panel)[0] or {}
    slug = graphmodel.meta_group_patch(gid)
    g = next((x for x in getattr(view, "groups", None) or ()
              if x.id == gid or (slug is not None and x.patch == slug)), None)
    if g is None:
        return {k: list(v) for k, v in placed.items()}
    return {nid: (list(placed[nid]) if nid in placed else None) for nid in g.nodes}


def open_patch_form(panel, g, update: bool = False) -> None:
    """The side pane's name / note form for group `g`: its name (or, to
    update, the patch's own name and note, the patches read asked at once
    at the click) filled in."""
    name, note = g.name, ""
    client = ui_client.of(panel) if update and g.patch else None
    rows = (client.patches(now=True) or []) if client is not None else []
    row = next((r for r in rows if r["slug"] == g.patch), None)
    if row is not None:
        name, note = row["title"] or g.name, row["note"]
    _state(panel)["patch_form"] = [g.id, name, note]


def _patch_form(panel, g, form: list) -> None:
    """The save-as-patch form: a name, a note, **Save** / **cancel**."""
    ui._micro("save as patch")
    w = imgui.get_content_region_avail().x
    imgui.set_next_item_width(w)
    _, form[1] = ui.input_text_with_hint("##graph.patch.name", "name", form[1])
    imgui.set_next_item_width(w)
    _, form[2] = ui.input_text_with_hint("##graph.patch.note", "note", form[2])
    if ui.chip("Save##graph.patch"):
        save_patch(panel, g.id, form[1], form[2])
    if imgui.is_item_hovered():
        ui.tooltip(SAVE_PATCH_TIP)
    imgui.same_line()
    if ui.chip("cancel##graph.patch"):
        _state(panel)["patch_form"] = None


def _patches_chip(panel) -> bool:
    """**patches** on the head: opens the patch picker (`ui_patch_picker`),
    a pick spawning at the canvas's centre — False with no library (a panel
    from a test without one: no library lines)."""
    client = ui_client.of(panel)
    if client is None or client.lines(dirty=False) is None:
        return False
    if ui.chip("patches##graph"):
        patchpick.open_picker(_state(panel), None)
    if imgui.is_item_hovered():
        ui.tooltip(PATCHES_TIP)
    return True


def _spawn_menu(panel, at, m: ui_menu.Menu) -> None:
    """The canvas's **spawn ▸**: the browser's list, each item
    spawning at the point the menu opened (`at`, canvas units) — in hand
    when that point is the add menu's (`InHand`)."""
    rows = patch_list(panel)
    if not rows:
        return
    st = _state(panel)

    def at_pointer(slug: str) -> None:
        px, py = panned(st)
        spawn(panel, slug, None if not at else (at[0] - px, at[1] - py),
              hand=isinstance(at, InHand))

    m.item(patchpick.MENU_LABEL, lambda: patchpick.open_picker(st, at), id="graph.pick.spawn")
    # The patches themselves, for the SEARCH only (`Row.search_only`): the
    # menu shows the picker where the submenu was.
    with m.sub("spawn", id="graph.find.spawn"):
        for row in rows:
            m.item(row["name"], lambda slug=row["slug"]: at_pointer(slug),
                   id=f"spawn.{row['slug']}", search_only=True,
                   tip="\n".join(x for x in (row["note"], row["words"]) if x))


def patch_picker(panel, st: dict) -> str | None:
    """The patch picker (`ui_patch_picker`) while it is asked for: a pick
    spawns the patch where the menu opened (in hand when that was the add
    menu's), or, opened on a cable, splices it in — the picker then lists
    only the patches that can be (`graphmodel.splice_refusal`). Returns the
    slug picked this frame."""
    s = patchpick.state(st)
    if s is None:
        return None
    at = s.get("at")
    view = st.get("view")
    cable = next((c for c in view.cables if c.id == s["cable"]), None) \
        if s.get("cable") and view is not None else None
    rows = patch_list(panel)
    if s.get("cable"):
        rows = [r for r in rows
                if graphmodel.splice_refusal(r["name"], r["ports"], graphmodel.IMAGE) is None]

    def land(slug: str) -> None:
        px, py = panned(st)
        if cable is not None:
            spawn(panel, slug, None if not at else (at[0] - px, at[1] - py), splice=cable)
            return
        spawn(panel, slug, None if not at else (at[0] - px, at[1] - py),
              hand=isinstance(at, InHand))

    return patchpick.draw(st, panel, rows, land)


def _group_menu(panel, st: dict, view: graphmodel.View, g, m: ui_menu.Menu) -> None:
    """A group's right-click menu: Open / Fold, Rename… (the side pane's
    name, the group selected), Ungroup, Delete group."""
    def form(update: bool = False) -> None:
        st["select_group"] = g.id
        open_patch_form(panel, g, update=update)

    m.note(g.name)
    m.item("fold" if g.open else "open", lambda: set_open(panel, g.id, not g.open))
    m.item("rename…", lambda: st.__setitem__("select_group", g.id))
    m.item("save as patch…", form)              # the side pane's form
    if g.patch:
        m.item("update patch", lambda: form(True))
    m.item("ungroup", lambda: ungroup(panel, g.id))
    m.item("delete group", lambda: delete_group(panel, g.id))


def _group_item(panel, st: dict, m: ui_menu.Menu) -> None:
    """The menus' **Group** item, while two nodes or more are selected."""
    sel = st.get("menu_sel") or []
    if len(sel) >= 2:
        m.item(f"group {len(sel)} nodes", lambda: group_nodes(panel, sel))


# ---------------------------------------------------------------- the thumbnails

def thumb_name(n: graphmodel.VNode) -> str:
    """The render node a canvas node's thumbnail is kept under, as the read
    says it (`VNode.picture`: an effect node's picture its slot 1's), else its
    render node's name (a channel's own), else the canvas id's."""
    return n.picture or getattr(n.ref, "name", None) or n.id.partition(":")[2]


def by_preview(n: graphmodel.VNode) -> bool:
    """Is node `n`'s picture output 1's — the page's `outputs.Preview`, the
    backdrop's own tap, not a thumbnail?"""
    return n.thumb == graphmodel.WINDOW_PIC and thumb_name(n) == "output.1"


def on_screen(rect, pos, size) -> bool:
    """Does a node at `pos`, `size` big (canvas units) meet `rect`
    ((left, top), (right, bottom)) — any part of it?"""
    (x0, y0), (x1, y1) = rect
    return (pos[0] < x1 and pos[0] + max(size[0], 1.0) > x0
            and pos[1] < y1 and pos[1] + max(size[1], 1.0) > y0)


def thumb_wants(st: dict, view: graphmodel.View, where) -> dict[str, str]:
    """The thumbnails this frame wants (name → how, `graphview.THUMBS`): every
    picture node drawn (`drawn_node`: not hidden by **preset only**, not
    idle off the canvas) and on screen (`on_screen`, `where(node id)` its
    (position, size)) — output 1 is the page's `Preview`, never one. A node
    off screen, hidden or collapsed off the canvas is never wanted, so it
    costs nothing."""
    rect = st.get("seen_rect")
    out: dict[str, str] = {}
    for n in view.nodes:
        if n.thumb is None or by_preview(n) or not drawn_node(st, n):
            continue
        if rect is not None and not on_screen(rect, *where(n.id)):
            continue
        out[thumb_name(n)] = thumb_how(st, n)
    for g in view.groups:               # a folded group's last picture outlet
        n = graphmodel.group_picture(view, g) if not g.open else None
        if n is None or n.thumb is None or by_preview(n):
            continue
        if rect is None or on_screen(rect, *where(g.id)):
            out[thumb_name(n)] = n.thumb
    return out


def tint_wants(st: dict, view: graphmodel.View, want: dict[str, str]) -> dict[str, str]:
    """While **tint cables** is lit, the segment pins a cable leaves whose
    node is wanted (SM3): a hue is read from a thumbnail, and a pin's picture
    has none otherwise. One copy each, only while the switch is lit."""
    if not st.get("tint"):
        return {}
    out: dict[str, str] = {}
    for c in view.cables:
        pin = view.pin_pictures.get(c.src_port)
        hit = view.owner(c.src_port) if pin else None
        if hit is not None and thumb_name(hit[0]) in want:
            out[pin] = graphmodel.PICTURE
    return out


def thumb_how(st: dict, n: graphmodel.VNode) -> str:
    """How node `n`'s thumbnail is asked for: the test card through it when
    its chip is lit; an effect that reaches nothing (faint, never
    built) its input or the card through it (`graphmodel.UNWIRED_PIC`); else
    its kind's word (`graphview.THUMBS`)."""
    if card_shown(st, n):
        return graphmodel.CARD_PIC
    if getattr(n, "faint", False) and has_card(n):
        return graphmodel.UNWIRED_PIC
    return n.thumb or graphmodel.PICTURE


def has_card(n: graphmodel.VNode) -> bool:
    """Can node `n`'s thumbnail be switched to the test card? An effect's
    can: the card is put through that one effect."""
    return n.thumb == graphmodel.PICTURE and graphmodel.is_a(n.ref, "Effect")


def card_shown(st: dict, n: graphmodel.VNode) -> bool:
    """Is node `n`'s thumbnail showing the test card through it?"""
    return has_card(n) and thumb_name(n) in st.get("card", ())


def toggle_card(st: dict, n: graphmodel.VNode) -> bool:
    """Switch node `n`'s thumbnail between its picture and the test card
    through it; what it shows now (True: the card). Nothing for a node
    with no card to show."""
    if not has_card(n):
        return False
    shown = st.setdefault("card", set())
    name = thumb_name(n)
    if name in shown:
        shown.discard(name)
        return False
    shown.add(name)
    return True


# the "card" chip in a thumbnail's top right corner: its size, and its inset
CHIP_W, CHIP_H, CHIP_IN = 38.0, 17.0, 4.0
CHIP_TIP_ON = ("Showing the test card through this effect: what it does to straight lines, "
               "a circle and flat colour. Nothing on the outputs changes. Click for its picture.")
CHIP_TIP_OFF = ("Showing this effect's picture. Click to show the test card through it "
                "instead (a Test card effect in the graph sets its grid). A view setting: not saved.")


def chip_rect(p0, width: float = NODE_W) -> tuple[tuple[float, float], tuple[float, float]]:
    """The chip's box for a thumbnail whose top left is `p0` (screen px)."""
    x1, y0 = p0[0] + width - CHIP_IN, p0[1] + CHIP_IN
    return (x1 - CHIP_W, y0), (x1, y0 + CHIP_H)


def in_rect(pos, rect) -> bool:
    (x0, y0), (x1, y1) = rect
    return x0 <= pos[0] < x1 and y0 <= pos[1] < y1


def has_map(n: graphmodel.VNode) -> bool:
    """Can node `n`'s body be switched to the shape map? A shape node's can."""
    return graphmodel.is_a(n.ref, "Shape")


def map_shown(st: dict, n: graphmodel.VNode) -> bool:
    """Is shape node `n`'s body showing its place in the shape map?"""
    return has_map(n) and n.id in st.get("shape_map", ())


def toggle_map(st: dict, n: graphmodel.VNode) -> bool:
    """Switch shape node `n`'s body between its picture and the shape map
    (`ui_shape_map.node_body`); what it shows now (True: the map)."""
    if not has_map(n):
        return False
    st.setdefault("shape_map", set()).symmetric_difference_update({n.id})
    return n.id in st["shape_map"]


MAP_WORD = "map"
MAP_TIP_ON = ("Showing this shape's place in the catalog: the shapes it descends from, gives "
              "and is kin to. Click for its picture. The side pane's console walks the graph.")
MAP_TIP_OFF = ("Showing this shape's picture. Click to show its place in the shape catalog "
               "instead. A view setting: not saved.")


def _chip(st: dict, n: graphmodel.VNode, p0, hovered: bool, word: str = "card") -> None:
    """The chip on node `n`'s thumbnail — "card" on an effect's, `MAP_WORD`
    on a shape's — drawn while the thumbnail is hovered or what it names
    is shown (lit then), and a click on it switches what the thumbnail
    shows (`toggle_card`, `toggle_map`)."""
    shown, toggle = (map_shown, toggle_map) if word == MAP_WORD else (card_shown, toggle_card)
    on = shown(st, n)
    if not (on or hovered):
        return
    a, b = chip_rect((p0.x, p0.y))
    over = hovered and in_rect(tuple(imgui.get_mouse_pos()), (a, b))
    if over:
        st["chip_hover"] = n.id
        if imgui.is_mouse_clicked(0):
            on = toggle(st, n)
    dl = imgui.get_window_draw_list()
    ground = (0.9, 0.9, 0.9, 0.95) if on else (0.0, 0.0, 0.0, 0.75 if over else 0.55)
    ink = (0.05, 0.05, 0.05, 1.0) if on else (0.9, 0.9, 0.9, 1.0)
    dl.add_rect_filled(imgui.ImVec2(*a), imgui.ImVec2(*b), ui.u32(imgui.ImVec4(*ground)), 3.0)
    size = imgui.calc_text_size(word)
    dl.add_text(imgui.ImVec2(a[0] + (CHIP_W - size.x) * 0.5, a[1] + (CHIP_H - size.y) * 0.5),
                ui.u32(imgui.ImVec4(*ink)), word)


def _where(st: dict, nid: str):
    k = ed.NodeId(_id(st, "n:" + nid))
    p, sz = ed.get_node_position(k), ed.get_node_size(k)
    h = sz.y if sz.y > 0 else graphmodel.HEAD_H + ui_graph_layout.THUMB_H
    return (float(p.x), float(p.y)), (float(sz.x) if sz.x > 0 else NODE_W, float(h))


def _want_thumbs(st: dict, view: graphmodel.View) -> None:
    """Ask the client for this frame's thumbnails (``node`` pictures,
    `thumb_wants`), and output 1's picture (``canvas`` ``output``) when its node
    is on screen; the size each picture node's thumbnail was copied from, by
    node id, in `st["pictures"]`."""
    client = st.get("thumbs")
    if client is None:
        return
    want = thumb_wants(st, view, lambda nid: _where(st, nid))
    want.update(tint_wants(st, view, want))
    if want:
        client.ask_pictures("node", want)
    sizes = st["pictures"] = {}
    for n in view.nodes:
        if n.thumb is not None:
            got = (client.picture("canvas", "output") if by_preview(n)
                   else client.picture("node", thumb_name(n)))
            sizes[n.id] = (None if got is None else got["size"] if by_preview(n)
                           else got["made_from"])
    rect = st.get("seen_rect")
    if any(by_preview(n) and drawn_node(st, n)
           and (rect is None or on_screen(rect, *_where(st, n.id)))
           for n in view.nodes):
        client.ask_pictures("canvas", ["output"])


def _body_of(st: dict, n: graphmodel.VNode):
    """(the picture, the shade it is drawn at) for node `n`'s body this
    frame: its thumbnail (the client's ``node`` picture) and its shade (1
    fresh, dimmed, 0 black) — a geometry's at `FAINT_PIC` of that; output 1's
    the client's ``canvas`` picture ``output``, always at 1 (it has no age: a
    frame that fails leaves its last picture lit). (None, 0) with none yet: a
    black box."""
    client = st.get("thumbs")
    if client is None:
        return None, 0.0
    if by_preview(n):
        pic = client.picture("canvas", "output")
        return (pic, 1.0) if pic is not None else (None, 0.0)
    pic = client.picture("node", thumb_name(n))
    if pic is None:
        return None, 0.0
    k = pic["shade"]
    if n.thumb in graphmodel.THUMB_FAINT:
        k *= FAINT_PIC
    return (pic if pic["glo"] else None), k


def _thumb(st: dict, n: graphmodel.VNode, last: bool = False) -> None:
    """Node `n`'s picture as its body: a black box from the title band's
    foot down `ui_graph_layout.THUMB_H` of the node's content, and from one side
    of the node to the other inside its border — no padding over it or
    beside it — the thumbnail fitted whole in it (`backdrop_rect`) at its
    shade. Where the picture is the `last` thing in its node (a collapsed
    one) the box runs on to the node's foot, rounded like it; GL's rows, so drawn upside down in v as the backdrop is."""
    p0 = imgui.get_cursor_screen_pos()
    if st.get("rec") is not None:               # `_node_shown`
        st["rec"].thumb = (p0.x, p0.y)
    imgui.dummy(imgui.ImVec2(NODE_W, ui_graph_layout.THUMB_H))
    hovered = imgui.is_item_hovered()
    if hovered:                                 # the hover gives details
        st["thumb_hover"] = n.id
    style = ed.get_style()
    pad, edge = style.node_padding, style.node_border_width     # (left, top, right, bottom)
    # the title row leaves one item gap over the first thing under its band
    q0 = imgui.ImVec2(p0.x - pad.x + edge, p0.y - imgui.get_style().item_spacing.y)
    # the node closes one item gap and its bottom padding under its last row
    foot = imgui.get_style().item_spacing.y + pad.w - edge if last else 0.0
    q1 = imgui.ImVec2(p0.x + NODE_W + pad.z - edge, p0.y + ui_graph_layout.THUMB_H + foot)
    round_ = max(style.node_rounding - edge, 0.0) if last else 0.0
    bottom = int(imgui.ImDrawFlags_.round_corners_bottom) if last else 0
    dl = imgui.get_window_draw_list()
    dl.add_rect_filled(q0, q1, ui.u32(imgui.ImVec4(*THUMB_GROUND)), round_, bottom)
    pic, k = _body_of(st, n)
    if map_shown(st, n) and st.get("map_panel") is not None:
        ui_shape_map.node_body(st["map_panel"], dl, (q0.x, q0.y, q1.x, q1.y), f"{n.ref.name}.form")
    elif pic is not None and k > 0.0 and pic["glo"] != 0:
        a, b = backdrop_rect((q0.x, q0.y), (q1.x - q0.x, q1.y - q0.y), pic["size"])
        # a picture that fills the box to its bottom corners is rounded with them
        fills = last and a[0] <= q0.x + 0.5 and b[0] >= q1.x - 0.5 and b[1] >= q1.y - 0.5
        dl.add_image_rounded(
            imgui.ImTextureRef(pic["glo"]), imgui.ImVec2(*a), imgui.ImVec2(*b),
            imgui.ImVec2(*pic["uv0"]), imgui.ImVec2(*pic["uv1"]), ui.u32(imgui.ImVec4(k, k, k, 1.0)),
            round_ if fills else 0.0, bottom if fills else 0)
    if has_card(n) and not st.get("far"):       # (zoomed out: too small to read or click)
        _chip(st, n, p0, hovered)
    elif has_map(n) and not st.get("far"):
        _chip(st, n, p0, hovered, MAP_WORD)
    words = graphmodel.mask_words(n) if k < 1.0 else ""
    if words:                                   # SM3: no mask, and it says why, on the node
        step = imgui.get_text_line_height_with_spacing()
        for i, line in enumerate(box_lines(words, imgui.calc_text_size, NODE_W - 12.0)):
            dl.add_text(imgui.ImVec2(p0.x + 6.0, p0.y + 6.0 + i * step), ui.u32(ui.WARN), line)


# as many lines of a mask node's refusal as sit in the picture's box
BOX_LINES = 4


def box_lines(words: str, measure, width: float) -> list[str]:
    """`words` broken at spaces to fit `width` (`measure(text).x`), at most
    `BOX_LINES` of them, the last ending "…" when some are left over."""
    lines: list[str] = []
    line = ""
    parts = words.split()
    for word in parts:
        wider = f"{line} {word}".strip()
        if line and measure(wider).x > width:
            if len(lines) == BOX_LINES - 1:
                while line and measure(f"{line}…").x > width:
                    line = line[:-1]
                return [*lines, f"{line}…"]
            lines.append(line)
            line = word
        else:
            line = wider
    return [*lines, line] if line else lines


def picture_hover(n: graphmodel.VNode, picture: tuple[int, int] | None = None,
                  gpu_ms: float | None = None, said: list[str] | tuple[str, ...] = ()) -> str:
    """What hovering a picture node's thumbnail says: its
    title, then `said`, the lines a collapsed text node shows under its title
    (`ui_client.PanelClient.node_lines`: param counts, picture ports, the
    node's own words, a switch's pick, "reaches nothing"), then the size of
    the `picture` its thumbnail was copied from ("1920×1080 picture"), then,
    for a node the GPU timer times, its time (the SYSTEM page's rolling
    median, "gpu 0.42 ms"). A line it has nothing for is left out."""
    lines = [n.label, *said]
    if picture is not None:
        noun = "mask" if n.thumb == graphmodel.MASK_PIC else "picture"
        lines.append(f"{picture[0]}×{picture[1]} {noun}")
    if gpu_ms is not None:
        lines.append(f"gpu {gpu_ms:.2f} ms")
    return "\n".join(lines)


def thumb_tip(st: dict, n: graphmodel.VNode) -> str:
    """Hovering node `n`'s thumbnail: `picture_hover` with the size its
    thumbnail was copied from (`st["pictures"]`), its GPU time from the
    SYSTEM page's medians (`st["gpu_ms"]`, by its render node's name), its
    lines as the client reads them, and its status when it has one."""
    if has_card(n) and st.get("chip_hover") == n.id:    # on the chip: what a click does
        return CHIP_TIP_ON if card_shown(st, n) else CHIP_TIP_OFF
    if has_map(n) and st.get("chip_hover") == n.id:
        return MAP_TIP_ON if map_shown(st, n) else MAP_TIP_OFF
    client = st.get("thumbs")
    tip = picture_hover(n, st.get("pictures", {}).get(n.id),
                        st.get("gpu_ms", {}).get(thumb_name(n)),
                        client.node_lines(n.id) if client is not None else ())
    if card_shown(st, n):
        tip += "\nshowing the test card through it"
    elif getattr(n, "faint", False) and has_card(n):
        tip += f"\n{graphmodel.UNFED_WORDS if n.unfed else graphmodel.UNWIRED_WORDS}"
    return tip + (f"\n{n.status}" if n.status else "")


def picture_sources(panel):
    """The client the canvas reads its pictures through this frame
    (`ui_client.of`), None for none: the thumbnails (``node``), output 1's
    picture (``canvas`` ``output``) and their hues (``hue``), all of the
    renderer of the deck the panel is on, whose graph the canvas draws. Each
    deck's thumbnails are its own; on the deck off air its output's thumbnail
    is what that deck would put on the output, the backdrop's picture, and
    what is on air is the inset's (``on_air``)."""
    return ui_client.of(panel)


def thumbnail_line(panel) -> str:
    """The SYSTEM page's line for the thumbnails: "thumbnails ·
    N copied · K repainted · M kept" — the copies the last frame made, how
    many of those painted a node again at the frame's size (one that paints
    into its consumer), and the thumbnails held; "" with no renderer that
    keeps any. The panel's deck's (`ui_client.PanelClient.thumbnails`)."""
    client = ui_client.of(panel)
    got = client.thumbnails() if client is not None else None
    if got is None:
        return ""
    return (f"thumbnails · {got['copied']} copied · {got['repainted']} repainted · "
            f"{got['kept']} kept")


def _port(st: dict, port: graphmodel.VPort, drawn: set[str]) -> None:
    text = ui.fit_text(port.name, NODE_W - 4 * PIN - 40)
    row, words = port_row(), imgui.get_font_size()
    y0 = imgui.get_cursor_pos_y()
    if port.direction == graphmodel.OUT:    # its words end at its pin, on the right
        gap = imgui.get_style().item_spacing.x
        wide = imgui.calc_text_size(text).x
        imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + max(0.0, NODE_W - PIN - gap - wide))
        _mid(y0, row, words)
        # a desk layer's port: lit while its layer is up, faint while down
        imgui.text_colored(ui.FAINT if not port.up else ui.TEXT if port.layer else ui.DIM, text)
        imgui.same_line(NODE_W - PIN)
        _mid(y0, row, PIN)
        _pin(st, port.pins[0], ed.PinKind.output, port, "", drawn,   # out past the node's edge
             room=(STUB_REACH, graphmodel.ROW_H), grow=GROW_RIGHT)
        return
    pitch = PIN + imgui.get_style().item_spacing.x    # base / mod / depth, side by side
    for i, pin in enumerate(port.pins):
        stub = pin.partition(":")[0] if port.param is not None else ""
        if i:
            imgui.same_line(i * pitch)
        _mid(y0, row, PIN)
        _pin(st, pin, ed.PinKind.input, port, stub, drawn, room=(pitch, graphmodel.ROW_H))
    imgui.same_line(len(port.pins) * pitch)
    _mid(y0, row, words)
    imgui.text_colored(ui.TEXT if port.patched else ui.DIM, text)


# how a cable is drawn, the canvas menu's **wires** chips: one curve whose
# handles grow with the run (the default); the widget's own curve from pin
# to pin; a curve forward and a wide round-cornered track under (or over)
# the nodes back; right-angled steps with rounded corners; a straight line
# between two stubs. Every style but the widget's is stroked by the page,
# under the nodes (`_under_nodes`).
SOFT, CURVE, TRACK, STEP, STRAIGHT = "default", "curve", "track", "step", "straight"
WIRE_STYLES = (SOFT, CURVE, TRACK, STEP, STRAIGHT)
OWN_STYLES = (SOFT, TRACK, STEP, STRAIGHT)      # stroked by the page, not the widget
WIRE_STUB = 18.0            # how far a wire runs level out of its pin before it turns
WIRE_ROUND = 10.0           # a step's corner radius
TRACK_ROUND = 48.0          # a track's corner radius
WIRE_LANE = 9.0             # from one wire to the next where several run back round a node
SOFT_MIN, SOFT_MAX = 30.0, 160.0    # a soft curve's handles, forward
SOFT_BACK = 80.0            # … and the least of them where it runs back
SOFT_BACK_MAX = 320.0
# imgui_node_editor's draw channel for its links: under every node
LINK_CHANNEL = 7
WIRE_FAINT = 0.12           # a faded cable's alpha (`wire_dim`)
WIRE_CLEAR = 1.0 / 255.0    # the widget's link under a wire the page strokes (0 is drawn white)
WIRES_TIP = ("how cables are drawn — default: a curve that loops wider the further back "
             "it runs; curve: the plain curve from pin to pin; track: a curve forward, a "
             "wide round track under the nodes back; step: right angles; "
             "straight: a line between two stubs")
WIRE_DIM_TIP = "fade every cable not on a selected or hovered node"


def rounded(points: list[tuple], r: float, steps: int = 5) -> list[tuple]:
    """`points` with each corner cut by a quadratic curve of about radius
    `r`, never more than half of either side it joins."""
    if len(points) < 3:
        return list(points)
    out = [points[0]]
    for p, q, n in zip(points, points[1:], points[2:]):
        a, b = math.dist(p, q), math.dist(q, n)
        k = min(r, a / 2, b / 2)
        if k <= 0:
            out.append(q)
            continue
        s = (q[0] + (p[0] - q[0]) * k / a, q[1] + (p[1] - q[1]) * k / a)
        e = (q[0] + (n[0] - q[0]) * k / b, q[1] + (n[1] - q[1]) * k / b)
        for i in range(steps + 1):
            t = i / steps
            u = 1.0 - t
            out.append((u * u * s[0] + 2 * u * t * q[0] + t * t * e[0],
                        u * u * s[1] + 2 * u * t * q[1] + t * t * e[1]))
    out.append(points[-1])
    return out


def soft_curve(a: tuple, b: tuple, steps: int = 28) -> list[tuple]:
    """One cubic from out pin `a` to in pin `b`, level at both: its handles
    half the run across, within `SOFT_MIN`…`SOFT_MAX`; where it runs back
    they grow with how far back and how far apart in height, from
    `SOFT_BACK` to `SOFT_BACK_MAX`, so the loop out of each pin is round."""
    (ax, ay), (bx, by) = a, b
    dx = bx - ax
    if dx >= 2 * WIRE_STUB:
        h = max(SOFT_MIN, min(SOFT_MAX, dx / 2))
    else:
        h = max(SOFT_BACK, min(SOFT_BACK_MAX, SOFT_BACK + (-dx) / 4 + abs(by - ay) / 4))
    return ui_graph_layout.cubic(a, (ax + h, ay), (bx - h, by), b, steps)


def back_way(a: tuple, b: tuple, boxes: list[ui_graph_layout.Box]) -> tuple[float, int]:
    """Where a wire from out pin `a` back to in pin `b` passes the nodes
    between them (`boxes`, canvas units): the height it runs at,
    `BACK_CLEAR` under the lowest or over the highest of those its run
    crosses — whichever is the shorter way round — and +1 (under) or -1."""
    (ax, ay), (bx, by) = a, b
    lo, hi = bx - WIRE_STUB, ax + WIRE_STUB
    span = [bx_ for bx_ in boxes if bx_[0] < hi and bx_[2] > lo]
    if not span:
        return (ay + by) / 2, 1
    floor = max(q[3] for q in span) + ui_graph_layout.BACK_CLEAR
    roof = min(q[1] for q in span) - ui_graph_layout.BACK_CLEAR
    down, up = (floor - ay) + (floor - by), (ay - roof) + (by - roof)
    return (floor, 1) if down <= up else (roof, -1)


def wire_path(style: str, a: tuple, b: tuple, boxes: list[ui_graph_layout.Box],
              lane: int = 0) -> list[tuple]:
    """An `OWN_STYLES` wire's points from out pin `a` to in pin `b` (canvas
    positions), `boxes` the drawn nodes'. SOFT is `soft_curve`. STRAIGHT
    is a line between two level stubs. STEP forward turns once, half way;
    TRACK forward is a soft curve. STEP and TRACK back leave and arrive
    level and pass under or over the nodes between (`back_way`), `lane`
    wires further out at every turn so several round one node nest; a
    track's corners are `TRACK_ROUND`, a step's `WIRE_ROUND`."""
    (ax, ay), (bx, by) = a, b
    if style == SOFT:
        return soft_curve(a, b)
    x0, x1 = ax + WIRE_STUB, bx - WIRE_STUB
    if style == STRAIGHT:
        return [a, (x0, ay), (x1, by), b]
    if x1 >= x0:
        if style == TRACK:
            return soft_curve(a, b)
        mx = (ax + bx) / 2
        return rounded([a, (mx, ay), (mx, by), b], WIRE_ROUND)
    my, way = back_way(a, b, boxes)
    out = lane * WIRE_LANE
    x0, x1, my = x0 + out, x1 - out, my + way * out
    r = (TRACK_ROUND if style == TRACK else WIRE_ROUND) + out
    return rounded([a, (x0, ay), (x0, my), (x1, my), (x1, by), b], r,
                   steps=10 if style == TRACK else 5)


def wire_lanes(view: graphmodel.View, xy: dict[str, tuple], wires) -> dict[str, int]:
    """The lane of each of `wires` (id, out pin, in pin) that runs back
    (its end not two `WIRE_STUB` right of its start): 0 the innermost, no two round the same node
    sharing one; the lower a wire leaves its node, the further in."""
    back = [(wid, a, b) for wid, a, b in wires
            if a in xy and b in xy and xy[b][0] - WIRE_STUB < xy[a][0] + WIRE_STUB]
    back.sort(key=lambda w: -xy[w[1]][1])
    used: dict[str, int] = {}
    out = {}
    for wid, a, b in back:
        s, d = graphmodel.node_of(view, a), graphmodel.node_of(view, b)
        out[wid] = lane = max(used.get(s, 0), used.get(d, 0))
        used[s] = used[d] = lane + 1
    return out


def _wire_points(st: dict, wid: str, a: str, b: str, boxes, lanes: dict[str, int]) -> bool:
    """An `OWN_STYLES` wire's points from pin `a` to pin `b`, kept in
    `st["curves"]` (so a drop onto it and a bundle's stripes follow it).
    False where either pin was not drawn."""
    xy = st["pin_xy"]
    if a not in xy or b not in xy:
        return False
    st["curves"][wid] = wire_path(st["wire_style"], xy[a], xy[b], boxes(), lanes.get(wid, 0))
    return True


@contextmanager
def _under_nodes():
    """The window's draw list, drawing under every node (the widget's own
    links' channel) until the block ends."""
    dl = imgui.get_window_draw_list()
    held = dl._splitter._current
    dl.channels_set_current(LINK_CHANNEL)
    try:
        yield dl
    finally:
        dl.channels_set_current(held)


WIRE_REACH_PX = 5.0         # screen px: how near a stroked wire the pointer is on it
WIRE_HOVER = imgui.ImVec4(1.0, 1.0, 1.0, 0.30)      # a hovered wire's halo
WIRE_PICKED = imgui.ImVec4(1.0, 1.0, 1.0, 0.60)     # a selected wire's
WIRE_HALO = 4.0             # how much wider than its wire a halo is
# the widget takes a click on the frame after the button is let go, and a
# click on the background clears the selection then: the page's own pick is
# set on each of this many frames after, so it is what stands
WIRE_CLICK_FRAMES = 3


def wire_under(curves: dict[str, list], thick: dict[str, float], at: tuple,
               reach: float) -> str | None:
    """The wire of `curves` (id → its points) nearest canvas point `at`,
    within `reach` of its edge (`thick`: id → its width); None."""
    best, best_d = None, None
    for wid, points in curves.items():
        d = min((ui_graph_layout._seg_dist(at, p, q) for p, q in itertools.pairwise(points)),
                default=None)
        if d is None:
            continue
        d -= thick.get(wid, 0.0) / 2
        if d <= reach and (best_d is None or d < best_d):
            best, best_d = wid, d
    return best


def _hovered_link(st: dict) -> int:
    """The canvas id of the wire under the pointer: the page's own answer
    for a wire it strokes (`_wire_pointer`), else the widget's; 0 for none."""
    if st["wire_style"] not in OWN_STYLES:
        return ed.get_hovered_link().id()
    wid = st.get("wire_hover")
    return _id(st, "c:" + wid) if wid else 0


def _wire_pointer(st: dict) -> None:
    """Hover, click and the marks of the wires the page strokes, by where
    they are drawn. The widget answers for its own link under each, which
    is clear and lies along another curve, so here the page decides:

    - `st["wire_hover"]`: the wire the pointer is on (`wire_under`), none
      over a node, a pin, the side pane or an open menu;
    - a click on that wire, let go without a drag, selects it (added to
      the selection with shift, ctrl or cmd held), and takes back the
      widget's own pick where the click also lay on a clear link: settled
      over the `WIRE_CLICK_FRAMES` after, once the widget has had the click;
    - a halo on the hovered wire and on every selected one."""
    if st["wire_style"] not in OWN_STYLES:
        st["wire_hover"] = None
        st["wire_click"] = None
        return
    curves, thick = st["curves"], st.setdefault("wire_thick", {})
    click = st.get("wire_click")
    if click is not None:                       # the widget has had the click
        ours, theirs, add = click["ours"], click["theirs"], click["add"]
        if theirs and theirs != ours:
            ed.deselect_link(ed.LinkId(theirs))
        if ours:
            ed.select_link(ed.LinkId(ours), add)
        click["frames"] -= 1
        if click["frames"] <= 0:
            st["wire_click"] = None
    free = (not _menu_up() and not st.get("over_details") and imgui.is_window_hovered()
            and not ed.get_hovered_node().id() and not ed.get_hovered_pin().id())
    m = imgui.get_mouse_pos()
    reach = WIRE_REACH_PX * st.get("zoom", 1.0)
    hover = wire_under(curves, thick, (m.x, m.y), reach) if free else None
    st["wire_hover"] = hover
    if imgui.is_mouse_clicked(0):               # what the press is on: the release may not say
        io = imgui.get_io()
        st["wire_press"] = None if not free else {
            "ours": _id(st, "c:" + hover) if hover else 0, "theirs": ed.get_hovered_link().id(),
            "add": bool(io.key_shift or io.key_ctrl or io.key_super), "frames": WIRE_CLICK_FRAMES,
            "at": (m.x, m.y)}
    if imgui.is_mouse_released(0):
        press, st["wire_press"] = st.get("wire_press"), None
        if (press is not None and (press["ours"] or press["theirs"])
                and math.dist(press["at"], (m.x, m.y)) <= reach):       # let go where it went down
            st["wire_click"] = press
    with _under_nodes() as dl:
        for wid, points in curves.items():
            picked = ed.is_link_selected(ed.LinkId(_id(st, "c:" + wid)))
            if not picked and wid != hover:
                continue
            dl.add_polyline([imgui.ImVec2(*at) for at in points],
                            ui.u32(WIRE_PICKED if picked else WIRE_HOVER),
                            thick.get(wid, WIRE) + WIRE_HALO, 0)


DASH, DASH_GAP = 9.0, 6.0   # a listening tag's cable: canvas units on, and off


def dashes(curve: list[tuple], on: float = DASH, off: float = DASH_GAP) -> list[list[tuple]]:
    """`curve` (points) cut into dashes `on` long, `off` apart, along its
    length, each the points it runs through; the first begins at its start."""
    out: list[list[tuple]] = []
    run: list[tuple] = [curve[0]] if curve else []
    left, lit = on, True
    for (x0, y0), (x1, y1) in itertools.pairwise(curve):
        length = math.hypot(x1 - x0, y1 - y0)
        at = 0.0
        while length - at > left:
            at += left
            p = (x0 + (x1 - x0) * at / length, y0 + (y1 - y0) * at / length)
            if lit:
                out.append([*run, p])
            lit, left = not lit, off if lit else on
            run = [p]
        left -= length - at
        if lit:
            run.append((x1, y1))
    if lit and len(run) > 1:
        out.append(run)
    return out


def _dash_stroke(st: dict, wid: str, a: str, b: str, col: imgui.ImVec4, thick: float) -> None:
    """Draw wire `wid` from pin `a` to pin `b` dashed, under the nodes: along
    the page's own points, else the curve the widget lays its (clear) link on.
    The dashes are kept while the wire lies where it did; whole when zoomed
    out (`st["far"]`), where they are too small to see."""
    xy = st["pin_xy"]
    own = st["curves"].get(wid)
    if own is None and (a not in xy or b not in xy):
        return
    if own is not None:
        st.setdefault("wire_thick", {})[wid] = thick
    key = (xy.get(a), xy.get(b), own[len(own) // 2] if own else None, bool(st.get("far")))
    held = st.setdefault("dash_runs", {}).get(wid)
    if held is None or held[0] != key:
        curve = own or ui_graph_layout.bezier(xy[a], xy[b], steps=48)
        runs = [curve] if st.get("far") else dashes(curve)
        held = st["dash_runs"][wid] = (key, [[imgui.ImVec2(*p) for p in run] for run in runs])
    colour = ui.u32(col)
    with _under_nodes() as dl:
        for run in held[1]:
            dl.add_polyline(run, colour, thick, 0)


def _wire_stroke(st: dict, wid: str, col: imgui.ImVec4, thick: float) -> None:
    """Draw wire `wid` along its points (`_wire_points`), under the nodes."""
    points = st["curves"].get(wid)
    st.setdefault("wire_thick", {})[wid] = thick
    if points:
        with _under_nodes() as dl:
            dl.add_polyline([imgui.ImVec2(*at) for at in points], ui.u32(col), thick, 0)


def _wire_faint(st: dict, view: graphmodel.View, wires) -> frozenset:
    """With `wire_dim` lit and a node selected or hovered: the ids of
    `wires` (id, out pin, in pin) on none of those nodes."""
    if not st["wire_dim"]:
        return frozenset()
    names = st["names"]
    keys = [k.id() for k in ed.get_selected_nodes()] + [ed.get_hovered_node().id()]
    focus = {names.get(k, "")[2:] for k in keys if k} - {""}
    if not focus:
        return frozenset()
    return frozenset(wid for wid, a, b in wires
                     if graphmodel.node_of(view, a) not in focus
                     and graphmodel.node_of(view, b) not in focus)


def _link_colour(st: dict, wid: str, col: imgui.ImVec4) -> tuple[imgui.ImVec4, imgui.ImVec4]:
    """A wire's colour as drawn (faded while `wire_faint` holds it) and as
    the widget's link is given it: clear where the page strokes the wire
    itself (`OWN_STYLES`), the link kept for its hover, selection and
    delete."""
    if wid in st["wire_faint"]:
        col = imgui.ImVec4(col.x, col.y, col.z, min(col.w, WIRE_FAINT))
    own = st["wire_style"] in OWN_STYLES and wid in st["curves"]
    return col, (imgui.ImVec4(col.x, col.y, col.z, WIRE_CLEAR) if own else col)
STRIPE = imgui.ImVec4(0.0, 0.0, 0.0, 0.30)      # a bundle's dark stripes
STRIPE_EVERY = 2.4          # from one stripe to the next along the wire, in wire widths
STRIPE_PART = 0.5           # …how much of that step a stripe covers
STRIPE_LEAN = 1.0           # how far a stripe leans along the wire, in half-widths (1: 45°)


def stripes(curve: list[tuple], wide: float,
            clear: float = 0.0) -> list[tuple[tuple, tuple, tuple, tuple]]:
    """The stripes on a wire `wide` units thick that runs along `curve` (its
    points), as a barber's pole wears them: one every `STRIPE_EVERY` widths
    of its length, each a parallelogram — two sides lying on the wire's two
    edges, so nothing of it shows past the wire, and two leaning along it.
    None within `clear` of either end, where the wire meets its pins."""
    out = []
    length = sum(math.dist(p, q) for p, q in itertools.pairwise(curve))
    done = 0.0
    half, step = wide / 2, wide * STRIPE_EVERY
    along, due = step * STRIPE_PART / 2, step / 2
    for (x0, y0), (x1, y1) in itertools.pairwise(curve):
        dx, dy = x1 - x0, y1 - y0
        run = math.hypot(dx, dy)
        if run <= 0:
            continue
        tx, ty = dx / run, dy / run
        nx, ny = -ty * half, tx * half                          # to one edge
        lx, ly = tx * half * STRIPE_LEAN, ty * half * STRIPE_LEAN
        ax, ay = tx * along, ty * along
        while due <= run:
            cx, cy = x0 + tx * due, y0 + ty * due
            at = done + due
            due += step
            if not clear <= at <= length - clear:
                continue
            out.append(((cx + nx + lx - ax, cy + ny + ly - ay), (cx + nx + lx + ax, cy + ny + ly + ay),
                        (cx - nx - lx + ax, cy - ny - ly + ay), (cx - nx - lx - ax, cy - ny - ly - ay)))
        due -= run
        done += run
    return out


def _stripe(st: dict, b: graphmodel.VBundle, a: str, z: str) -> None:
    """What tells a bundle from a cable at a glance: dark stripes on its
    wire (`stripes`), along the curve the widget draws between pins `a`
    and `z` (`ui_graph_layout.bezier`) or the page's own (`st["curves"]`); fainter
    with a dormant bundle. The stripes are kept while the wire's ends and
    width hold, and not drawn zoomed out (`st["far"]`), where they are too
    small to see."""
    xy = st["pin_xy"]
    if st.get("far") or a not in xy or z not in xy:
        return
    wide = bundle_thickness(b.count)
    own = st["curves"].get(b.id)
    key = (xy[a], xy[z], wide, own[len(own) // 2] if own else None)
    held = st.setdefault("stripe_quads", {}).get(b.id)
    if held is None or held[0] != key:
        # (many short pieces: a stripe keeps to the curve where it bends)
        curve = own or ui_graph_layout.bezier(xy[a], xy[z], steps=48)
        held = st["stripe_quads"][b.id] = (key, [
            (imgui.ImVec2(*p0), imgui.ImVec2(*p1), imgui.ImVec2(*p2), imgui.ImVec2(*p3))
            for p0, p1, p2, p3 in stripes(curve, wide, clear=2 * PIN)])
    col = ui.u32(imgui.ImVec4(STRIPE.x, STRIPE.y, STRIPE.z,
                              STRIPE.w * (0.6 if b.dormant else 1.0)))
    dl = imgui.get_window_draw_list()
    for p0, p1, p2, p3 in held[1]:
        dl.add_quad_filled(p0, p1, p2, p3, col)


def _cable(st: dict, c: graphmodel.VCable, a: str | None = None,
           b: str | None = None) -> tuple[imgui.ImVec4, float]:
    """One cable, from pin `a` to pin `b` (its own ends, or a collapsed
    node's stub for a render cable). Returns the colour and the width it
    was drawn in."""
    k = st.get("tints", {}).get(c.id)          # tinted while the switch is lit
    if k is None:
        k = _input_colour(st, c) or KIND_COLOURS.get(c.kind) or COLOURS.get(c.type, ui.DIM)
    col = imgui.ImVec4(k.x, k.y, k.z, DORMANT_ALPHA if c.dormant else k.w)
    if c.type == graphmodel.VALUE:
        u = c.live if c.live is not None else 0.0
        thick = THIN + (THICK - THIN) * max(0.0, min(1.0, abs(u)))
    else:
        thick = WIRE
    lit = st.get("onto_lit")                # a hot node dragged — the spotlight
    if lit is not None and lit.get("hot"):
        if c.id == lit["best"] or c.id in lit["tie"]:
            col, thick = DROP_COLOUR, DROP_WIRE
        elif c.id not in lit.get("cold", ()):
            # every other cable that could take the node dims; one that never
            # could (`cold`) keeps its colour
            col = imgui.ImVec4(col.x, col.y, col.z, min(col.w, SPOT_ALPHA))
    col, link = _link_colour(st, c.id, col)
    if c.kind == graphmodel.LISTEN:         # stroked dashed by the page (`_dash_stroke`)
        link = imgui.ImVec4(col.x, col.y, col.z, WIRE_CLEAR)
    ed.link(ed.LinkId(_id(st, "c:" + c.id)), ed.PinId(_id(st, a or c.src_port)),
            ed.PinId(_id(st, b or c.dst_port)), link, thick)
    return col, thick


def _input_colour(st: dict | None, c: graphmodel.VCable) -> imgui.ImVec4 | None:
    """The named input's colour (`ui_ribbon.COLOURS`) where one moves the param
    cable `c` ends on, else None."""
    pid, panel = port_param(c.dst_port), (st or {}).get("map_panel")
    if pid is None or panel is None or c.kind in KIND_COLOURS:
        return None
    rgb = ui_ribbon.cable_colour(panel, pid)
    return None if rgb is None else imgui.ImVec4(*rgb, 1.0)


def bundle_thickness(count: int) -> float:
    """A bundle's line: a single cable's resting width, a
    little more for each cable past the first, capped at `BUNDLE_MAX`."""
    return min(BUNDLE_MAX, WIRE + BUNDLE_STEP * max(0, count - 1))


def _bundle_colour(b: graphmodel.VBundle, st: dict | None = None) -> imgui.ImVec4:
    """What a bundle carries: its kind's colour when every cable is of one kind
    that has its own (`KIND_COLOURS`) or from one named input
    (`_input_colour`), else its type's."""
    kinds = {c.kind for c in b.cables}
    k = KIND_COLOURS.get(kinds.pop()) if len(kinds) == 1 else None
    heard = {None if t is None else (t.x, t.y, t.z) for t in (_input_colour(st, c) for c in b.cables)}
    if len(heard) == 1 and (one := heard.pop()) is not None:
        k = imgui.ImVec4(*one, 1.0)
    return k or COLOURS.get(b.type, ui.DIM)


def _bundle(st: dict, b: graphmodel.VBundle, a: str | None = None,
            z: str | None = None) -> tuple[imgui.ImVec4, float]:
    """Several cables drawn as one wire (`graphmodel.VBundle`): coloured
    by what it carries, as thick as it is many, faint while dormant.
    Returns the colour and the width it was drawn in."""
    k = _bundle_colour(b, st)
    col = imgui.ImVec4(k.x, k.y, k.z, DORMANT_ALPHA if b.dormant else k.w)
    lit = st.get("onto_lit")
    thick = bundle_thickness(b.count)
    if lit is not None and lit.get("hot"):  # a dragged node's spotlight —
        if any(c.id == lit["best"] or c.id in lit["tie"] for c in b.cables):
            col, thick = DROP_COLOUR, max(thick, DROP_WIRE)     # the cable it lands in is here
        elif not all(c.id in lit.get("cold", ()) for c in b.cables):
            col = imgui.ImVec4(col.x, col.y, col.z, min(col.w, SPOT_ALPHA))
    col, link = _link_colour(st, b.id, col)
    ed.link(ed.LinkId(_id(st, "c:" + b.id)), ed.PinId(_id(st, a or b.src_port)),
            ed.PinId(_id(st, z or b.dst_port)), link, thick)
    return col, thick


def _said(v: float | None) -> str:
    return "not live" if v is None else f"{v:.2f}"


def cable_tip(view: graphmodel.View, c: graphmodel.VCable) -> str:
    """What hovering a cable says: from and to, the reading, the depth."""
    src = view.owner(c.src_port)
    dst = view.owner(c.dst_port)
    a = f"{src[0].label} {src[1].name}" if src and src[1] else c.src_port
    b = f"{dst[0].label} {dst[1].name}" if dst and dst[1] else c.dst_port
    lines = [f"{a}  →  {b}  ({c.dst_port.partition(':')[0]})"]
    if c.kind != "render":
        lines.append(f"reading {_said(c.live)}")
    if c.depth is not None:
        lines.append(f"depth {c.depth:+.2f}")
    if c.label:
        lines.append(c.label)
    if c.dormant:
        lines.append("dormant")
    return "\n".join(lines)


def _hover(st: dict, view: graphmodel.View, panel=None) -> None:
    if _menu_up():
        return          # a menu swallows the canvas under it, words and all
    if panel is not None and ui_ribbon.holding(panel):
        return          # what the ribbon holds says its own words
    if st.get("onto_lit") is not None:
        return          # a node drag's own words (`_drag_preview`) are not covered
    tip = None
    names = st["names"]
    link = _hovered_link(st)
    pin = ed.get_hovered_pin().id()
    node = ed.get_hovered_node().id()
    if link:
        cid = names.get(link, "")[2:]
        bundle = st["bundles"].get(cid)
        c = next((x for x in view.cables if x.id == cid), None) if bundle is None else None
        tip = (graphmodel.bundle_tip(view, bundle) if bundle is not None
               else cable_tip(view, c) if c is not None else None)
    elif pin and graphmodel.is_group_pin(names.get(pin, "")):
        g = graphmodel.view_group_of_pin(view, names[pin])
        port = g.port(names[pin]) if g is not None else None
        if port is not None:
            rows = [c.words for c in g.rows.get(port.id, ())]
            tip = "\n".join([f"{g.name} · {port.name}", *rows[:graphmodel.TIP_ROWS]])
    elif pin and graphmodel.is_stub(names.get(pin, "")):
        n = view.node(graphmodel.stub_node(names[pin]))
        if n is not None:
            side = "in" if graphmodel.pin_kind(names[pin]) == graphmodel.STUB_IN else "out"
            tip = (f"{n.label} {side}: {n.wires} cable{'s' if n.wires != 1 else ''}\n"
                   f"drag a cable here to pick one of its ports")
    elif pin:
        hit = view.owner(names.get(pin, ""))
        if hit is not None and hit[1] is not None:
            port = hit[1]
            stub = names.get(pin, "").partition(":")[0] if port.param else ""
            tip = (f"{port.param or port.addr or port.id}{'  ' + stub if stub else ''}\n"
                   f"{port.name}: {_said(port.live)}")
            tip += hidden_by(st, view, names.get(pin, ""))
    elif node:
        n = view.node(names.get(node, "")[2:])
        err = st.get("errors", {}).get(n.id) if n is not None else None
        g = group_at(view, names.get(node, "")[2:]) if n is None else None
        if g is not None:
            tip = group_tip(panel, view, g) if panel is not None else g.name
        elif err:                             # a compile error is its hover
            tip = f"{n.label}\n{err}"
        elif n is not None and n.thumb is not None and st.get("thumb_hover") == n.id:
            tip = thumb_tip(st, n)          # on its picture
        elif n is not None and n.faint:
            tip = (f"{n.label}\n{UNFED_TIP.format(need=_said_of(n).needs or 'a picture') if n.unfed else FAINT_TIP}"
                   + (f"\n{n.status}" if n.status else ""))
        elif n is not None and n.children:
            names = graphmodel.channel_names(n)
            tip = "\n".join([n.label, n.status, *([", ".join(names)] if names else [])])
        elif n is not None and n.status:
            tip = f"{n.label}\n{n.status}"
    if tip:
        ed.suspend()
        ui.tooltip(tip)
        ed.resume()


# ---------------------------------------------------------------- render edits
#
# The render graph's edits: a drag's
# handler is `CREATE[type]` (image / geometry / mask → `_create_render`), a
# deleted cable's `DELETE["render"]`, a deleted node's
# `DELETE_NODE["render" / "output"]`; each handler accepts or rejects the
# widget's item itself. Each is a command the engine lands as one undo
# step only when it lands (`_node_said`, `cable_send`), queued for the
# scene-setter slot; what the page does with its reply runs when the reply
# is heard (`PanelClient.ask`). A refusal is the status line's warning; a
# landing's words are `st["said"]`.





def _note(st: dict, why: str | None) -> None:
    """The head after an edit: a refusal's words (`why`), or none for an
    edit that landed — and either way the last render edit's line goes
    (a render landing puts its own back after this). Inside one delete of
    a selection (`st["held"]` present) the first refusal's words stay for
    the frame: a later landing or refusal there does not wipe them."""
    st["said"] = ""
    if st.get("held"):
        return
    st["note"] = why or ""
    if why and "held" in st:
        st["held"] = True


def new_link() -> tuple[int, int] | None:
    """The two pins' widget ids of a cable being dragged this frame, in drag
    order, or None."""
    a, b = ed.PinId(), ed.PinId()
    if ed.query_new_link(a, b) and a.id() and b.id():
        return a.id(), b.id()
    return None


def new_node() -> int | None:
    """The widget id of the pin a cable is being dragged from into EMPTY
    canvas this frame, or None (the editor's `QueryNewNode`: the drag has
    no other pin under it)."""
    p = ed.PinId()
    if ed.query_new_node(p) and p.id():
        return p.id()
    return None


def _create_render(panel, st: dict, view: graphmodel.View, a: str, b: str) -> None:
    """An image / geometry / mask cable dragged (either end first): checked
    while it is held — red, and the words a loadable patch file would get — and a
    wire when it is let go: the ``wire`` verb, asked dry while held."""
    src, dst = (b, a) if graphmodel.is_output(b) and not graphmodel.is_output(a) else (a, b)
    client = ui_client.of(panel)
    if client is None:
        return
    cmd = Command("wire", dst, {"from": src})
    why = client.would(cmd, epoch=getattr(view, "epoch", None))
    if why:
        _drag_tip(why)
        ed.reject_new_item(imgui.ImVec4(*REFUSED_RGB), WIRE)
    elif ed.accept_new_item(COLOURS[graphmodel.IMAGE], WIRE):
        _node_said(panel, st, cmd)


def _delete_render_cable(panel, st: dict, view: graphmodel.View, c) -> None:
    """Delete pressed on a render cable: its wire out of the section
    (any wire — the run's, the look-back's, the scene's geometry; only
    one the section does not have is refused, in words, when the reply is
    heard: the cable is drawn again). A cable of a render node this delete
    takes out goes with the node, saying nothing over the node's words;
    if the engine refuses the node, the cable is taken out on its own."""
    gone = st.get("dropped") or {}
    node = next((gone[nid] for p in (c.src_port, c.dst_port)
                 if (nid := view.pins.get(p, ("",))[0]) in gone), None) if view is not None else None
    if ui_client.of(panel) is None:
        ed.reject_deleted_item()
        return
    if node is not None:
        node.then(lambda why: disconnect(panel, c) if why is not None else None)
    else:
        disconnect(panel, c)
    ed.accept_deleted_item()


def _delete_render_node(panel, st: dict, view: graphmodel.View, n) -> None:
    """Delete pressed on a render node: any node of the section out of the
    graph with its wires; a window keeps itself, its wires
    gone (said, accepted as an edit: the node stays drawn); the camera is
    the look's one, refused in words when the reply is heard (the node is
    drawn again)."""
    st.setdefault("dropped", {})[n.id] = delete_render_node(panel, st, n)
    ed.accept_deleted_item(False)


def delete_render_node(panel, st: dict, n) -> ui_client.Asked:
    """A render node deleted (the Delete key, its menu): an idle one the
    picker brought on goes off the canvas (`take_off`); any other out of
    the section (the ``drop`` verb), its reveal with it once it lands.
    Comes to the refusal, or None."""
    if take_off(st, n) is not None:
        return ui_client.Asked.now(None)

    def heard(answer: tuple[dict, str | None]) -> str | None:
        if answer[1] is None:
            st.setdefault("revealed", set()).discard(n.id)
        return answer[1]
    return _node_said(panel, st, Command("drop", n.id)).then(heard)


EFFECTS_GROUP = "effects"             # the picker group the effect picker replaces
PICKED_CABLE_GONE = "that cable is gone"


def effect_picker(panel, st: dict, view: graphmodel.View) -> str | None:
    """The effect picker (`ui_effect_picker`) while it is asked
    for — its tiles every effect file the menu's effects ▸ listed, as the
    engine lists them (`Surface.effects`), with their previews. A pick does
    what the menu's row did (`pick_effect`). Returns the file picked this frame."""
    s = fxpick.state(st)
    if s is None:
        return None
    return fxpick.draw(st, panel, lambda f: pick_effect(panel, view, s, f))


def pick_effect(panel, view: graphmodel.View, s: dict, file: str) -> ui_client.Asked:
    """The picker's click on `file`: in "add" mode `add_render` where the
    menu opened (unwired, as effects ▸ <file> was); in "insert" mode
    `insert_effect` on the cable the menu was opened on (wired, as insert ▸
    effects ▸ <file> was). Comes to the refusal, or None."""
    if s.get("mode") == "insert":
        c = next((x for x in view.cables if x.id == s.get("cable")), None)
        if c is None:
            return ui_client.Asked.now(PICKED_CABLE_GONE)
        return insert_effect(panel, c, file, s.get("at"))
    return _add_picked(panel, "effect", file, s.get("at"))


def render_picker(panel, at, m: ui_menu.Menu) -> None:
    """The picker's render items as the client reads them
    (`PanelClient.picker`), grouped by primitive: starters ▸ at the top
    (`graphmodel.STARTERS`), then scene ▸, pictures ▸ (the dream; R28's
    switch over the channels under the switch), media ▸
    (channel, a new one at the next free letter; the segment), masks ▸, effects ▸ and slot on ▸.
    Each item adds a new node, numbered by the id rule (a second shape is
    `shape.2`). A node lands unwired (faint, "reaches nothing") where the menu opened (`at`,
    canvas units); the starter and the channels' switch land wired."""
    client = ui_client.of(panel)
    rows = client.picker() if client is not None else []
    items = [(r["kind"], r["file"], r["label"]) for r in rows]
    for group in dict.fromkeys(r["group"] for r in rows):
        mine = [(r["kind"], r["file"], r["label"]) for r in rows if r["group"] == group]
        if group == EFFECTS_GROUP:              # the picker, not a submenu
            m.item(fxpick.MENU_LABEL,
                   lambda: fxpick.open_picker(_state(panel), "add", at),
                   id=f"graph.pick.{group}")
            # The files themselves, for the SEARCH only (`Row.search_only`):
            # the menu shows the tile picker where the submenu used to be,
            # and a person typing "acid" means the effect, not the dialog.
            with m.sub(group, id=f"graph.find.{group}"):
                for kind, f, label in mine:
                    if kind == "effect" and f:
                        m.item(label,
                               lambda f=f: _add_picked(panel, "effect", f, at),
                               id=f"graph.find.{group}.{f}", search_only=True)
            continue
        with m.sub(group, id=f"graph.pick.{group}"):
            for kind, f, label in mine:
                if kind == "channels":               # (their own submenu)
                    continue
                m.item(label, lambda kind=kind, f=f: _add_picked(panel, kind, f, at))
                if kind == "switch":
                    _channels_menu(panel, items, at, m)


def _add_picked(panel, kind: str, file: str | None, at) -> ui_client.Asked:
    """A picker's item picked: a render node of `kind` added (`add_render`)
    where the menu opened. Comes to the refusal, or None."""
    return add_render(panel, kind, file, at)


def _channels_menu(panel, items, at, m: ui_menu.Menu) -> None:
    """"switch over the channels ▸ faces media", under the
    picker's switch: one undo step (`Edit.switch_channels`), the new switch
    put where the menu opened."""
    ports = [(port, label) for kind, port, label in items if kind == "channels"]
    if not ports:
        return
    with m.sub("switch over the channels"):
        for port, label in ports:
            m.item(label, lambda port=port: switch_channels(panel, port, at))


def switch_channels(panel, port: str, at=None) -> ui_client.Asked:
    """A switch over the patch's channels into `port` (the graph verb
    ``switch_channels``), one undo step, put where the menu opened once it
    lands. Comes to the refusal, or None."""
    st = _state(panel)

    def landed(got: dict) -> None:
        if got.get("added"):
            _place_new(panel, f"render:{got['added']}", at)
    return side_ask(panel, st.get("view"), Command("switch_channels", port),
                    f"switch over the channels into {port}", landed)


def add_render(panel, kind: str, file: str | None = None, at=None) -> ui_client.Asked:
    """A render node the picker adds (the ``add_node`` verb, `file` what it
    is of), one undo step, put where the menu opened — a starter's group
    laid left to right from there. Comes to the refusal, or None."""
    return _add_node(panel, kind, file, at).then(lambda a: a[1])


def add_starter(panel, which: str, cable=None, at=None) -> ui_client.Asked:
    """A starter (``add_node`` of a ``starter``) — on picture cable `cable`
    (a drawn cable or its two ends), from its menu, or (None) from the
    picker — one undo step, its new nodes laid left to right from where the
    menu opened. Comes to the refusal, or None."""
    into = None if cable is None else list(
        cable_ends(cable) if isinstance(cable, graphmodel.VCable) else cable)
    return _add_node(panel, "starter", which, at, into=into).then(lambda a: a[1])


def insert_node(panel, cable: graphmodel.VCable, kind: str, file: str | None = None,
                inlet: str | None = None, at=None) -> ui_client.Asked:
    """A render cable's "insert ▸":
    a new node of `kind` (`graphview.INSERT_PORTS`;
    an effect `file`) made and spliced into the cable in one undo step
    (`Edit.insert_node`), put where the menu opened (on the cable), never
    left to the layout. A kind with several inlets and no `inlet` chosen
    opens the chooser instead (`st["onto"]` with `insert`: the pick calls
    this again with the inlet). Comes to the refusal, or None."""
    client = ui_client.of(panel)
    ins = tuple(client.inlets(kind)) if client is not None else ()
    if len(ins) > 1 and inlet is None:
        _state(panel)["onto"] = {"node": None, "insert": (kind, file), "cables": [cable.id],
                                 "inlets": ins, "at": at, "open": True}
        return ui_client.Asked.now(None)
    return _add_node(panel, kind, file, at, into=list(cable_ends(cable)), inlet=inlet).then(
        lambda a: a[1])


def _node_said(panel, st: dict, cmd: Command, label: str = "") -> ui_client.Asked:
    """One node verb queued (`PanelClient.ask`), one undo step named
    `label` (else what `_step_label` says); what comes of it: its result and
    None, or ``{}`` and the refusal in the engine's words. A verb that names
    the view's ids (a node, a pin, a cable's ends) is sent under the epoch
    the page's view was read in. Said as a render edit is, when heard: the
    refusal on the status line (`_note`), else the landing's words as its line."""
    client = ui_client.of(panel)
    if client is None:
        return ui_client.Asked.now(({}, None))
    named = cmd.verb != "add_node" or "into" in cmd.args
    epoch = getattr(st.get("view"), "epoch", None) if named else None

    def heard(reply) -> tuple[dict, str | None]:
        if not reply.ok:
            why = reply.refusal.words if reply.refusal is not None else ""
            _note(st, why)
            return {}, why
        got = reply.results[0] if reply.results else {}
        _note(st, None)
        st["said"] = got.get("said", "")
        return got, None
    return client.ask(cmd, label=label or _step_label(cmd), epoch=epoch, heard=heard)


def set_node(panel, nid: str, what: str, value) -> ui_client.Asked:
    """Render node `nid`'s setting `what` (``draw``, ``blend``, ``device``,
    ``key``) set to `value`: the ``set_node`` verb, one undo step, said on
    the head. Comes to the refusal, or None."""
    return _node_said(panel, _state(panel), Command("set_node", nid, {what: value})).then(
        lambda a: a[1])


def _step_label(cmd: Command) -> str:
    """A node verb's undo step in words: "add effect wobble", "delete
    mod.3", "blend render:composite.1", "wire scene → output.1.image"."""
    if cmd.verb == "add_node":
        return " ".join(["add", cmd.id, *([str(cmd.args["of"])] if cmd.args.get("of") else [])])
    if cmd.verb == "drop":
        return f"delete {cmd.id}"
    if cmd.verb == "wire":
        return f"wire {cmd.args.get('from')} → {cmd.id}"
    return " ".join([*cmd.args, cmd.id]) if cmd.verb == "set_node" else cmd.verb


def _layout_at(st: dict, at) -> list[int]:
    """Canvas point `at` (the menu's, panned) in layout units."""
    px, py = panned(st)
    return [round(at[0] - px), round(at[1] - py)]


def _add_node(panel, kind: str, of: str | None = None, at=None, *, into=None,
              inlet: str | None = None) -> ui_client.Asked:
    """A node the picker or an insert ▸ adds: the ``add_node`` verb, its
    start at `at` (the menu's point; an `InHand` point picks what it made
    up). Each node it made is drawn (`reveal_node`); one the patch already
    held a place for is put at `at` on this panel alone (`_place_new`),
    once landed. Comes to (the canvas ids made, None), or ([], the refusal)."""
    st = _state(panel)
    args: dict = {}
    if of is not None:
        args["of"] = of
    if at:
        args["at"] = _layout_at(st, at)
    if into is not None:
        args["into"] = list(into)
    if inlet is not None:
        args["inlet"] = inlet
    def heard(answer: tuple[dict, str | None]) -> tuple[list[str], str | None]:
        got, why = answer
        if why is not None or not got:
            return [], why
        made, laid = list(got.get("nodes", ())), got.get("laid", {})
        for nid in made:
            if at and nid not in laid:
                _place_new(panel, nid, at)
            else:
                reveal_node(st, nid)
        if isinstance(at, InHand) and made:
            pick_up(panel, made)
        return made, None
    return _node_said(panel, st, Command("add_node", kind, args)).then(heard)

def insert_effect(panel, cable: graphmodel.VCable, file: str, at=None) -> ui_client.Asked:
    """A render cable's "insert ▸ effects ▸ <file>": the next
    instance of `file` onto it — `insert_node` for an effect."""
    return insert_node(panel, cable, "effect", file, None, at)


def render_node_menu(panel, n, m: ui_menu.Menu, menu: dict | None = None) -> None:
    """A render node's menu items, as the engine says what it offers
    (`PanelClient.node_menu`, `menu` when read already): a composite's
    blend, a point cloud's **device ▸**, an effect's slots (**add slot**, **remove slot k**), black is clear on any
    picture node, a picture node's "add feedback after"
    (`_feedback_after_menu`, `add_feedback_after`), delete. Each a node verb
    (``set_node``, ``add_node``, ``drop``)."""
    st = _state(panel)
    client = ui_client.of(panel)
    if menu is None:
        menu = client.node_menu(n.id) if client is not None else None
    r = (menu or {}).get("render")
    if r is not None:
        name = r["name"]

        def setting(what: str, value) -> None:
            set_node(panel, n.id, what, value)
        for how in r["blends"]:
            m.item(f"laid {how}", lambda how=how: setting("blend", how))
        if r["kind"] == "cloud":
            # the device it draws, named by hand (nothing is picked when a
            # device connects): the registry's cloud devices, and none
            with m.sub(CLOUD_DEVICE_ITEM):
                for role in r["devices"]:
                    m.item(role or "none", lambda role=role: setting("device", role),
                           checked=role == r["device"])
        if r["kind"] == "effect":
            # one more picture through the effect, on its own node; and
            # each slot past the first taken off again
            m.item(SLOT_ITEM, lambda: _add_node(panel, "slot", name), tip=SLOT_TIP)
            for slot, k in r["slots"]:
                m.item(f"remove slot {k}", lambda slot=slot: _node_said(
                    panel, st, Command("drop", f"rout:{slot}")))
        if r["keyable"]:
            # black is clear on any picture node — its knobs then on
            # the selection (`key.<name>.*`)
            on = r["keyed"]
            m.item(KEY_ITEM, lambda: setting("key", not on), checked=on, tip=KEY_TIP)
        if r["feeds"] is not None:
            _feedback_after_menu(panel, n.id, [tuple(f) for f in r["feeds"]], m)
    m.item("delete", lambda: delete_render_node(panel, _state(panel), n),
           variant="destructive")


FEEDBACK_AFTER = "add feedback after"
# a point cloud's menu: the device it draws
CLOUD_DEVICE_ITEM = "device"
# an effect's menu item for one more slot, and what it says
SLOT_ITEM = "add slot"
SLOT_TIP = ("One more picture through this effect: its own image and aux in and its own "
            "picture out, with the same knobs.")
# a picture node's menu item, and what it says
KEY_ITEM = "black is clear"
KEY_TIP = ("This node's dark parts become transparent, so what is under it shows "
           "through. Its level, softness and the rest are on the selection.")


def _feedback_after_menu(panel, nid: str, feeds: list[tuple[str, str]],
                         m: ui_menu.Menu) -> None:
    """A picture node's "add feedback after": the
    feedback starter on the cable out of it — one cable, the item itself;
    several, a submenu naming each port it feeds; none, the item disabled
    with why (`graphmodel.FEEDBACK_FEEDS_NOTHING`). The loop lands under the
    node's box (`add_feedback_after`, `node_below`)."""
    if not feeds:
        m.item(f"{FEEDBACK_AFTER}: {graphmodel.FEEDBACK_FEEDS_NOTHING}", enabled=False)
    elif len(feeds) == 1:
        m.item(FEEDBACK_AFTER, lambda: add_feedback_after(panel, nid, feeds[0]))
    else:
        with m.sub(FEEDBACK_AFTER):
            for feed in feeds:
                m.item(f"→ {feed[1]}", lambda feed=feed: add_feedback_after(panel, nid, feed))


def node_below(st: dict, nid: str) -> tuple[float, float] | None:
    """The canvas point just under node `nid`'s box as the editor last drew
    it (its real position and size, expanded or collapsed: `GAP` below its
    bottom-left), or None when the editor has no box for it — the node
    menu's feedback lands there, never on the node's own rows."""
    if st.get("editor") is None or st["ids"].get("n:" + nid) is None:
        return None
    ed.set_current_editor(st["editor"])
    k = ed.NodeId(_id(st, "n:" + nid))
    size = ed.get_node_size(k)
    if size.y <= 0:
        return None
    p = ed.get_node_position(k)
    return (p.x, p.y + size.y + graphmodel.GAP)


def add_feedback_after(panel, nid: str, feed: tuple[str, str], at=None) -> ui_client.Asked:
    """The feedback starter (`add_starter("feedback")`) on picture cable
    `feed` (its two ends, as the node menu's read names the cables out of
    node `nid`'s picture) — the node menu's "add feedback after", one undo
    step, its three nodes laid left to right from `at`, else from under the
    node's box as the editor last drew it (`node_below`), else from where
    the menu opened. Comes to the refusal, or None."""
    if at is None:
        st = _state(panel)
        at = node_below(st, nid) or st.get("menu_at")
    return add_starter(panel, "feedback", tuple(feed), at)


# ---------------------------------------------------------------- the selection

def _selection(st: dict, view: graphmodel.View):
    """The selected cable or node (the first), as ("cable", VCable) or
    ("node", VNode); None. Asked of last frame's canvas."""
    if st["editor"] is None:
        return None
    ed.set_current_editor(st["editor"])
    names = st["names"]
    for lk in ed.get_selected_links():
        cid = names.get(lk.id(), "")[2:]
        b = st["bundles"].get(cid)
        if b is not None:                       # a bundle's rows
            return ("bundle", b)
        c = next((x for x in view.cables if x.id == cid), None)
        if c is not None:
            return ("cable", c)
    for nk in ed.get_selected_nodes():
        n = view.node(names.get(nk.id(), "")[2:])
        if n is not None:
            return ("node", n)
        g = group_at(view, names.get(nk.id(), "")[2:])
        if g is not None:
            return ("group", g)
    return None


def sel_words(sel) -> str:
    """The selection chip's words: a node's label, a
    group's name, else the kind ("cable", "bundle"); "" with nothing."""
    if sel is None:
        return ""
    what, obj = sel
    if what == "node":
        return str(getattr(obj, "label", "") or what)
    if what == "group":
        return str(getattr(obj, "name", "") or what)
    return what


def bundle_head(view: graphmodel.View, b) -> str:
    """A bundle's two ends as its hover's first line says them: "<from>  →  <to>"."""
    s, d = view.node(b.src), view.node(b.dst)
    return f"{s.label if s else b.src}  →  {d.label if d else b.dst}"


def _side(panel, st: dict, view: graphmodel.View, sel) -> None:
    what, obj = sel
    if what != "bundle" or not any(_same_row(c.ref, st.get("focus")) for c in obj.cables):
        st["focus"] = None                      # another selection: no row first
    if what == "bundle":                        # each of its rows
        b = obj
        ui._micro("bundle")
        imgui.text_wrapped(bundle_head(view, b))
        roles = _node_mode_roles(b)
        if roles:
            imgui.text_disabled(f"{b.count} cable{'s' if b.count != 1 else ''}")
            imgui.text_wrapped(graphmodel.LEAVE_WORDS)
            for role in roles:
                _leave_chip(panel, role)
        else:
            imgui.text_disabled(f"{b.count} cable{'s' if b.count != 1 else ''} · "
                                f"{graphmodel.EXPAND_TO_EDIT} on the canvas")
        imgui.separator()
        rows = [c.ref for c in b.cables if c.kind == "route"]
        focus = next((r for r in rows if _same_row(r, st.get("focus"))), None)
        if focus is not None:                   # the route just made: first
            rows = [focus] + [r for r in rows if r is not focus]
        route_rows(panel, rows)
        for c in b.cables:                      # the rest: a desk row, a subscriber …
            if c.kind != "route":
                imgui.text_disabled(ui.fit_text(
                    f"{c.words}  {c.label}".rstrip(),
                    imgui.get_content_region_avail().x))
        return
    if what == "cable":
        c = obj
        if c.kind == graphmodel.NODE_MODE:
            ui._micro(NODE_CHIP)
            _route_row(panel, view, c)
            imgui.text_wrapped(graphmodel.LEAVE_WORDS)
            if c.ref is not None:
                _leave_chip(panel, c.ref[0])
            return
        ui._micro(c.kind)
        _route_row(panel, view, c)
        return
    if what == "group":
        imgui.push_id(f"graph.side.{obj.id}")
        try:
            _group_side(panel, st, view, obj)
        finally:
            imgui.pop_id()
        return
    n = obj
    imgui.push_id(f"graph.side.{n.id}")
    try:
        _node_side(panel, st, view, n)
    finally:
        imgui.pop_id()


FRAME_READINGS = ("render", "output", "channel")    # nodes whose port readings are not content
TEMPO_NODE = "group:tempo"
TEMPO_SAID = "One clock for both decks, on the head above too: a patch never moves it."


def side_words(n: graphmodel.VNode) -> graphmodel.NodeWords:
    """What the read says of node `n` for its side pane (`VNode.words`);
    nothing for a node of the engine's own view."""
    return n.words if n.words is not None else graphmodel.NodeWords()


def _dive(panel, name: str):
    """Where the view of shape node `name` is inside its fractal, as
    `ui_shape.fractal_lines` reads it (``path``, ``inside``); None for none."""
    client = ui_client.of(panel)
    got = client.dive(name) if client is not None else None
    return None if got is None else SimpleNamespace(path=got["path"], inside=got["inside"])


def _node_side(panel, st: dict, view: graphmodel.View, n: graphmodel.VNode) -> None:
    """A selected node's side panel, under its name line (`_name_line`: a
    breadcrumb from its section, the controllers a patch can point at it,
    its kind): an effect's strip, a modifier's editor, or its status, a
    switch's chips (`_switch_block`) and a row per param (`_param_rows`); a
    node with no param keeps its patched ports' readings in words."""
    if graphmodel.is_a(n.ref, "Effect"):
        _name_line(panel, n, n.label)
        ui_fx.strip(panel, n.ref.effect)
        _key_rows(panel, n)
        return
    if n.kind == "macro":
        _name_line(panel, n, "macro " + n.id.partition(".")[2])    # (the label is a field below)
        ui_macro.draw(panel, n.id)
        return
    if n.kind == "modifier" and ui_routing._modifier(panel, n.id) is not None:
        _name_line(panel, n, "")                # (its editor names it: "mod 1")
        if ui_routing.modifier_block(panel, n.id, stacked=True):    # the MODIFIERS strip's editor
            ui_routing.remove_modifier(panel, n.id)
        return
    if graphmodel.is_a(n.ref, "Shape"):
        _wireframe(panel, n.ref.name)
        _shape_console(panel, n.ref.name)
        ui_shape_map.draw_atlas(panel)
    words = side_words(n)
    # a frame node's header says its id and its params' prefix
    _name_line(panel, n, words.head if n.kind in graphmodel.FRAME_VKINDS else n.label,
               about=TEMPO_SAID if n.id == TEMPO_NODE else "")
    if n.status:
        imgui.push_text_wrap_pos(0.0)               # (a placeholder's says what to do: long)
        imgui.text_disabled(n.status.partition(" · id ")[0]
                            if n.kind in graphmodel.FRAME_VKINDS else n.status)
        imgui.pop_text_wrap_pos()
    if n.kind == "device":
        _sends_block(panel, view, n)
    if graphmodel.is_a(n.ref, "Shape"):         # the shape's panel: its state in sections
        ui_shape.draw(panel, n.ref.name, [pid for _, pids in side_groups(panel, n) for pid in pids],
                      _dive(panel, n.ref.name))
        return
    if graphmodel.is_a(n.ref, "PatternNode"):   # the pattern's panel: its state in sections
        ui_pattern.draw(panel, n.ref.name,
                        [pid for _, pids in side_groups(panel, n) for pid in pids])
        return
    name = n.id.partition(":")[2] if n.id.startswith("render:") else ""
    if words.canvas == CAMERA_KIND:             # a camera's panel: its state in sections
        wires = view.wires
        ui_camera.draw(panel, name, [pid for _, pids in side_groups(panel, n) for pid in pids],
                       tuple(w.node for w in wires if w.src == name and w.port == "camera"),
                       n.label)
        return
    if words.canvas == "scene":                 # a scene's panel: what it draws, through what
        _scene_block(panel, view, name)
        return
    if words.canvas == INSTANCES_KIND:          # an instancing node's panel: its copies
        wires = view.wires
        ui_instances.draw(panel, name, [pid for _, pids in side_groups(panel, n) for pid in pids],
                          next((w.src for w in wires if w.node == name
                                and w.port == "geometry"), None), n.label)
        return
    if graphmodel.is_a(n.ref, "SwitchNode"):
        _switch_block(panel, view, n)
    if graphmodel.is_a(n.ref, "PointCloud"):
        _cloud_device_row(panel, view, n)
    if is_pad_node(panel, n):                   # the pad, drawn: what each control does
        # its readout (map, faithful, lanes, cockpit), as on SYSTEM; the header steps them too
        ui_nav.combo(panel, "ui.pad_view", width=-1)
        ui_pad.inline(panel)
        if panel._view_of("pad.dial.left") is not None:     # …and its sticks as dials, this deck's
            imgui.spacing()
            ui._micro("dials")
            panel._dials()
        return                                  # — the picture says what the port lines would
    if _kinect_pane(panel, n):                  # a Kinect's controls and telemetry
        return
    if ui_analyzers.is_analyzer_node(n):        # an analyzer device: meters, knobs, its strip
        ui_analyzers.body(panel, n.ref)
        ui_routing.inputs_block(panel)      # what the tags match against
        return
    if ui_interface.is_interface_node(n):       # an interface: its channels, its analyzers' map
        ui_interface.body(panel, n.ref)
        ui_routing.inputs_block(panel)      # what the tags match against
        return
    if n.kind == "channel":                     # a channel: picture, bin, source, transport
        ui_media.body(panel, words.letter or "a")
        return
    if n.id == TEMPO_NODE and ui_tempo.shown(panel):   # the clock: the head's block and more
        ui_tempo.view(panel)
        return
    if n.kind == "lfo":                         # an LFO: its scope above its knobs
        ui_lfo.view(panel, n.id)
    if ui_hands.HANDS_NODE.fullmatch(name):      # a hands node: its own block (the
        ui_hands.ghost_node(panel, name)          # tracker's page is the tracker's node)
        return
    if ui_hands.GUIDE_NODE.fullmatch(name):      # a guide's settings: its own block
        ui_hands.guide_node(panel, name)
        return
    if _param_rows(panel, st, n):
        return
    if n.kind in FRAME_READINGS:            # (a source's readings are its content; a picture
        return                              # node's "image: not live" says nothing)
    for port in n.ports:
        if port.patched and port.group != "sends":   # (a send port's row is `_sends_block`'s)
            imgui.text_disabled(f"{port.name}: {_said(port.live)}")


SENDS_HEAD = "sends out"
SEND_TIP = "Lit: the value is going out. Click to hold it."
STOP_TIP = "Stop sending this value"


def _sends_block(panel, view: graphmodel.View, n: graphmodel.VNode) -> None:
    """The values going out to device node `n`, a row each: the port and
    what feeds it, its switch and a × that stops it."""
    sent = [c for c in view.cables if c.kind == graphmodel.SINK
            and graphmodel.node_of(view, c.dst_port) == n.id]
    if not sent:
        return
    imgui.spacing()
    ui._micro(SENDS_HEAD)
    for c in sent:
        src, dst = view.owner(c.src_port), view.owner(c.dst_port)
        if src is None or dst is None or src[1] is None or dst[1] is None:
            continue
        on = c.ref.enabled
        key = f"{c.ref.source}>{c.ref.target}"
        if ui.lit_chip(f"{'on' if on else 'off'}##graph.side.send.{key}", on):
            _sink_send(panel, c, "enable", "hold" if on else "send", on=not on)
        if imgui.is_item_hovered():
            ui.tooltip(SEND_TIP)
        imgui.same_line()
        if ui.lit_chip(f"×##graph.side.stop.{key}", False):
            _sink_send(panel, c, "unroute", "stop")
        if imgui.is_item_hovered():
            ui.tooltip(STOP_TIP)
        imgui.same_line()
        words = f"{dst[1].name} ← {src[0].label} {src[1].name}"
        shown = ui.fit_text(words, imgui.get_content_region_avail().x)
        imgui.text(shown)
        if shown != words and imgui.is_item_hovered():
            ui.tooltip(words)
    imgui.spacing()


def _node_mode(panel, nid: str) -> dict | None:
    """Node mode on node `nid`, as the panel's client reads it
    (`PanelClient.node_mode`); None with no client or no node desk."""
    client = ui_client.of(panel)
    return client.node_mode(nid) if client is not None else None


NODE_CHIP = "node mode"
OTHER_DECK_TIP = "It is on the other Deck: this brings it here. Its player stays where it is, and moving the player brings it back."
ASLEEP = "dormant: {role} is on the other Deck"
FILLS = {"gamepad": "sticks, triggers and free button pairs"}   # what a chip fills, by kind


def node_mode_words(h: dict, nid: str) -> list[str]:
    """What the side pane says of controller `h` (one of the node mode
    read's) on node `nid`: its map, in control order, then what stayed and
    what did not fit (the read's ``map``). Nothing is paged."""
    if h["node"] != nid:
        return []
    out = list(h["map"])
    if not h["on_here"]:
        out.append(ASLEEP.format(role=h["role"]))
    return out


DESK_ICONS = {"gamepad": "gamepad_2"}    # a controller's icon by its kind (Lucide's names) …
DESK_ICON = "sliders_vertical"           # … and any other kind's: a desk of knobs and faders


DESKS = "graph.side.desks"           # the popup: the controllers a patch can point at this node
DESKS_LABEL = "controllers##graph.side.node_mode"
DESKS_TIP = "Point a controller at this node"
DESKS_GAP = 6.0          # px between the controllers' chip and the kind's tag


DESKS_HEAD = "point here"
ON_NODE_TIP = "On this node. Pick to leave it."
MOVE_TIP = "On {node} now: pick to move it here."


def enter_node_mode(panel, role: str, nid: str) -> None:
    """Controller `role` onto node `nid`: the ``enter_node_mode`` verb, one
    undo step, landed the next frame; a refusal said on the status line."""
    _node_mode_send(panel, Command("enter_node_mode", nid, {"role": role}), "node mode")


def leave_node_mode(panel, role: str) -> None:
    """Controller `role` off its node: the ``leave_node_mode`` verb, one undo
    step, landed the next frame; a refusal said on the status line."""
    _node_mode_send(panel, Command("leave_node_mode", role), "leave node mode")


def _node_mode_send(panel, cmd: Command, label: str) -> None:
    client = ui_client.of(panel)
    if client is None:
        return

    def heard(reply) -> None:
        if not reply.ok and reply.refusal is not None:
            client.warn(reply.refusal.words)

    if not client.send(cmd, label=label, heard=heard):
        client.warn(client.said)


def desk_rows(panel, nm: dict, nid: str, m: ui_menu.Menu) -> None:
    """Entering node mode, as a menu's rows under the heading **point
    here**: one per controller a patch can point at selected node `nid`
    (`nm`, the node mode read of it), its name and its kind's icon
    (`DESK_ICONS`). Picking one points it here — moves it, where it is on
    another node, which its hover says — greyed with the reason when it may
    not; a controller on this node is checked, and picking it leaves, with
    **bring <role> here** under it while its player is elsewhere. A
    controller with nothing to point at here has no row. An edit of the
    patch on the deck the panel looks at, one undo step; a refusal is
    said."""
    def entering(h: dict, label: str, rid: str, tip: str) -> None:
        why = h["refusal"]
        m.item(label, (lambda: enter_node_mode(panel, h["role"], nid)) if why is None else None,
               id=rid, enabled=why is None, tip=why or tip, icon=DESK_ICONS.get(h["kind"], DESK_ICON))

    headed = False
    for h in nm["controllers"]:
        role = h["role"]
        rid = f"graph.side.node_mode.{role}"
        if h["node"] != nid and h["refusal"] == NODE_MODE_NO_PARAMS.format(
                node=nid.removeprefix("render:")):
            continue                    # nothing to point at: no row, rather than a grey one
        if not headed:
            m.heading(DESKS_HEAD)
            headed = True
        if h["node"] != nid:
            tip = OTHER_DECK_TIP if not h["on_here"] else (
                f"Fill {role}'s {FILLS.get(h['kind'], 'knobs and faders')} with this node's "
                "params, saved in this patch. One undo step.")
            if h["node"]:
                tip = MOVE_TIP.format(node=h["node"].removeprefix("render:")) + "\n" + tip
            entering(h, role, rid, tip)
            continue
        m.item(role, lambda role=role: leave_node_mode(panel, role), id=rid, checked=True,
               tip=ON_NODE_TIP, icon=DESK_ICONS.get(h["kind"], DESK_ICON))
        # saved here, its player elsewhere: the operator's "you're on this for a while"
        if not h["on_here"]:
            entering(h, f"bring {role} here", f"{rid}.bring", OTHER_DECK_TIP)


def desks_here(nm: dict, nid: str) -> list[dict]:
    """The controllers on node `nid`, in the desk's order."""
    return [h for h in nm["controllers"] if h["node"] == nid]


def _desk_chip(panel, nm: dict, n: graphmodel.VNode) -> None:
    """The one chip a selected node's controllers sit behind, a text line
    tall: lit and named for the controller on this node (the first, "+N"
    for more), else its icon alone. A click opens their menu (`desk_rows`)
    under it."""
    here = desks_here(nm, n.id)
    st = _state(panel)
    hit = ui.word_chip(DESKS_LABEL, *_desk_face(here), lit=bool(here), slim=True)
    if imgui.is_item_hovered():
        ui.tooltip(DESKS_TIP)
    if hit:
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        st["desks_at"] = (lo.x, lo.y, hi.x - lo.x, hi.y - lo.y)
        imgui.open_popup(DESKS)
    _popup(panel, DESKS, lambda m: desk_rows(panel, nm, n.id, m), anchor=st.get("desks_at"))


def _desk_face(here: list[dict]) -> tuple[str, str]:
    """(icon, words) of the controllers' chip: the first controller on the
    node and how many more, or the plain desk icon and no word."""
    if not here:
        return DESK_ICON, ""
    more = f" +{len(here) - 1}" if len(here) > 1 else ""
    return DESK_ICONS.get(here[0]["kind"], DESK_ICON), here[0]["role"] + more


def _desk_words(panel, nm: dict, n: graphmodel.VNode) -> None:
    """Under a selected node's name: the map of each controller on it, in
    the cable's colour, wrapped — what did not fit is listed whole, however
    narrow the pane."""
    here = desks_here(nm, n.id)
    if not here:
        return
    imgui.push_style_color(imgui.Col_.text, KIND_COLOURS[graphmodel.NODE_MODE])
    for h in here:
        for line in node_mode_words(h, n.id):
            imgui.text_wrapped(line)
    imgui.pop_style_color()


def _pointing(panel, n: graphmodel.VNode) -> dict | None:
    """Node mode's read of node `n` when a controller can be pointed at it
    and there is a row to offer (`desk_rows`); else None."""
    nm = _node_mode(panel, n.id)
    if nm is None or not nm["pointable"]:
        return None
    m = ui_menu.Menu(DESKS)
    desk_rows(panel, nm, n.id, m)
    return None if m.empty() else nm


def is_pad_node(panel, n: graphmodel.VNode) -> bool:
    """Is `n` the node of the pad the panel's picture reads (`panel.pad`:
    the first gamepad entry with a controller now), whatever its role is called ("edge" or "xbox",
    not only "pad")? A second pad's node is
    not: the picture and its mappings are the primary pad's."""
    return n.kind == "device" and getattr(n.ref, "kind", "") == "gamepad" and bool(
        getattr(n.ref, "primary", False))


def wire_px(side: float, fb_scale: float) -> int:
    """The wireframe's square in framebuffer px: the box's logical `side`
    × the window's framebuffer scale (2 on a Retina screen), so it is drawn
    1:1 and stays sharp."""
    return max(16, round(side * max(fb_scale, 1.0)))


WIRE_PICTURE = "wire"     # the shape's wireframe, a picture by name (`surface.pictures`)


def _shape_console(panel, name: str) -> None:
    """The shape map's console for shape node `name` (`ui_shape_map.console`):
    beside its wireframe and as tall, where the pane has the room; else
    under it, the pane's width."""
    side = min(imgui.get_content_region_avail().x, WIRE_MAX)
    gap = imgui.get_style().item_spacing.x
    room = imgui.get_content_region_avail().x - side - gap
    if side >= 16.0 and room >= ui_shape_map.CONSOLE_MIN_W:
        imgui.same_line()
        ui_shape_map.console(panel, f"{name}.form", (room, side))
    else:
        ui_shape_map.console(panel, f"{name}.form", (imgui.get_content_region_avail().x,
                                                    ui_shape_map.CONSOLE_H))


def _wireframe(panel, name: str) -> None:
    """Shape node `name`'s side panel: a black square as wide as the column
    (at most `WIRE_MAX`) holding the renderer's wireframe of that shape
    (the ``wire`` picture, `Surface.picture`: the edges alone, drawn on the
    GPU at the end of each frame while this asks) — the renderer of the deck
    the panel is on. Black until its first picture, or with no renderer."""
    side = min(imgui.get_content_region_avail().x, WIRE_MAX)
    if side < 16.0:
        return
    p0 = imgui.get_cursor_screen_pos()
    imgui.dummy(imgui.ImVec2(side, side))
    if imgui.is_item_hovered():
        ui.tooltip(WIRE_TIP)
    p1 = imgui.ImVec2(p0.x + side, p0.y + side)
    dl = imgui.get_window_draw_list()
    dl.add_rect_filled(p0, p1, ui.u32(imgui.ImVec4(*THUMB_GROUND)))
    client = ui_client.of(panel)
    if client is None:
        return
    px = wire_px(side, imgui.get_io().display_framebuffer_scale.x)
    client.ask_pictures(WIRE_PICTURE, [f"{name}:{px}"])
    got = client.picture(WIRE_PICTURE, name)
    if got is None:
        return
    dl.add_image(imgui.ImTextureRef(got["glo"]), p0, p1,
                 imgui.ImVec2(*got["uv0"]), imgui.ImVec2(*got["uv1"]))   # GL's rows: upside down in v


# ---------------------------------------------------------------- a node's controls

FOLD_AT = 12             # more param rows than this: each group under its own header
UNWIRED = imgui.ImVec4(0.58, 0.58, 0.61, 0.55)   # an input chip nothing feeds: faint
OPEN_TIP = ("Show this node's section in the side pane, with it selected there "
            "(its ← chip comes back here)")


def side_groups(panel, n: graphmodel.VNode) -> list[tuple[str, list[str]]]:
    """The node's param rows for the side panel, as (group, [param id]) in
    the order its ports are drawn: within a group the patched ports first,
    then the rest in port order. A param is drawn once (a macro's knob is
    two ports); an alias is left out (the param behind it is the row), and
    so is one the deck does not hold (`PanelClient.describe`)."""
    client = ui_client.of(panel)
    groups: dict[str, list[graphmodel.VPort]] = {}
    seen: set[str] = set()
    for port in n.ports:
        pid = port.param
        if pid is None or pid in seen:
            continue
        rec = client.describe(pid) if client is not None else None
        if rec is None or rec.get("alias"):
            continue
        seen.add(pid)
        groups.setdefault(port.group, []).append(port)
    return [(g, [p.param for p in sorted(ports, key=lambda p: not p.patched)])
            for g, ports in groups.items()]


def _key_rows(panel, n: graphmodel.VNode) -> None:
    """A keyed effect's black is clear knobs (`key.<name>.*`) under
    its strip, which shows only the effect file's own params; a node of any
    other kind has them among its rows (`graphview.OWNERS`)."""
    client = ui_client.of(panel)
    if client is None:
        return
    pids = [p.param for p in n.ports if p.param is not None]
    pids = [pid for pid in dict.fromkeys(pids)
            if (rec := client.describe(pid)) is not None and rec["group"] == KEY_GROUP]
    if not pids:
        return
    imgui.separator()
    ui._micro(KEY_ITEM)
    for pid in pids:
        _param_row(panel, pid)          # (a toggle its checkbox, as on any node)


def _param_rows(panel, st: dict, n: graphmodel.VNode) -> bool:
    """Every param of node `n` as the panel's own row: the same widgets, so an edit is the param's — undo, the
    loadable patch's dirt and the modulation as on every page. Several groups get a
    small header each; more than `FOLD_AT` rows fold each group under a
    collapsing header, the node's primary group (the first, the one that
    names it: the faces pattern's "pattern" run) and a group
    holding a patched port open at first, the open state kept per node
    (``st["side_open"]``). False: no param."""
    groups = side_groups(panel, n)
    if not groups:
        return False
    imgui.separator()
    fold = sum(len(pids) for _, pids in groups) > FOLD_AT
    opened = st.setdefault("side_open", {}).setdefault(n.id, {})
    patched = {p.group for p in n.ports if p.param is not None and p.patched}
    for g, pids in groups:
        name = group_title(g) or "params"
        if fold:
            if g not in opened:
                opened[g] = g in patched or g == groups[0][0]
            imgui.set_next_item_open(opened[g], imgui.Cond_.always)
            opened[g] = imgui.collapsing_header(f"{name} · {len(pids)}##fold.{g}")
            if not opened[g]:
                continue
        elif len(groups) > 1:
            ui._micro(name)
        pads = node_pads(n, pids)
        done: set[str] = set()
        for pid in pids:
            if pid in done:
                continue
            if pid in pads:
                got, label, flip = pads[pid]
                done.update(got)
                ui_fields.inline_pad(panel, got, label, flip)
                imgui.dummy(imgui.ImVec2(0.0, ui_kit.mod("tokens").SPACE[3]))
            else:
                _param_row(panel, pid)
    return True


def node_pads(n: graphmodel.VNode, pids) -> dict[str, tuple[tuple[str, ...], str, str]]:
    """The pads node `n`'s pane draws among `pids` (the read's, `NodeWords.pads`:
    `params.NODE_PADS` for its kind): {the first of a pad's param ids in `pids`: (its param ids,
    label, flip)}. A pad whose params are not all among `pids` is left to
    its rows."""
    out = {}
    for got, label, flip in side_words(n).pads:
        if all(pid in pids for pid in got):
            out[min(got, key=pids.index)] = (got, label, flip)
    return out


def _param_row(panel, pid: str) -> None:
    """One param in the side panel as the kit's field for its kind
    (`ui_fields.labelled`): a slider field, a select under its label, a
    switch or a button — an edit is the param's, with its right-click menu
    (Learn / Unbind) on the label."""
    k = ui_kit.begin(panel)
    x, y, w, _ = ui_kit.block(0.0)
    h = ui_fields.labelled_h(panel, pid)
    with ui_kit.mod("uictx").chrome(k):
        ui_fields.labelled(panel, k, pid, (x, y, w, h))
    ui_kit.end_block((x, y, w, h + ui_kit.mod("tokens").SPACE[3]))


def _page_of_group(group: str) -> str | None:
    """The section whose params are group `group` (`ui_pane.SECTIONS`)."""
    for key, _, groups, _ in ui_pane.SECTIONS:
        if group in groups:
            return key
    return None


def _env_sel(k: int):
    def sel(panel) -> None:
        from . import ui_env
        ui_env.open_drawer(panel, k)
    return sel


# a device entry's kind for the Leap (its role is whatever the config names it),
# and the source schemes a hands device publishes
LEAP_KIND = "hands"
HAND_SCHEMES = ("hand", "hands")


def _stands_for_hands(n: graphmodel.VNode) -> bool:
    """Is device node `n` the Leap: a listed device of the hands kind, or the
    grey placeholder for hand rows the registry has no device for?"""
    if getattr(n.ref, "kind", "") == LEAP_KIND:
        return True
    return n.placeholder and any(
        (p.addr or "").partition(":")[0].partition("@")[0] in HAND_SCHEMES for p in n.ports)


def page_node(n: graphmodel.VNode) -> str | None:
    """The section node `n` stands for, when its controls are all there and
    the selection would only point at it: a click on it shows that section
    in place of the selection, and the selection's view, asked for while it
    is selected, shows it too. The meta controller's things, whose sections
    are `ui.META_SECTIONS`: the Leap's device node (hands), an output
    window and All outputs (output), and the group node of those sections'
    params — output and hands. None for every other node, which keeps its
    selection view — an analyzer's device node and the Canvas among them,
    whose controls are their own rows. Pure: no imgui."""
    if n.kind == "device" and _stands_for_hands(n):
        return "hands"
    if n.id == f"render:{CANVAS}":       # its controls are its own rows
        return None
    if n.kind == "output":                      # a window's node and All outputs
        return "output"
    if n.kind == "group":
        key = _page_of_group(n.id.partition(":")[2])    # the group's key; the label is words
        return key if key in ui.META_SECTIONS else None
    return None


def _asked(st: dict) -> bool:
    """A selection asked for by code that the canvas has not made yet
    (`_select`): until it lands, the selected node is the one going."""
    return any(k in st for k in ("select_node", "select", "select_group", "deselect"))


def home_page(n: graphmodel.VNode):
    """The page node `n`'s controls live on, as (page key, selector): the
    selector, called with the panel, selects the node's item there (None:
    nothing to select) — the side panel's "open on <PAGE>" chip. None for a
    page node (`page_node`: its selection is its page) and for a node with
    no page: a switch (the side panel is its control), a modifier (GRAPH is
    its editor), an LFO, a media channel, the shape and the faces pattern
    (each one's selection view is its whole editor), a hands node and its
    guide (each one's selection is its own block; the tracker's page is the
    tracker device node's), a macro, a controller. Pure: no imgui."""
    if page_node(n) is not None:
        return None
    voice = graphmodel.voice_of(n.id)
    if voice is not None:
        scheme, k = voice
        return ("seq", _env_sel(k)) if scheme == "env" else None
    if n.kind == graphmodel.SEQ:
        return ("seq", None)
    if n.kind == "group":
        key = _page_of_group(n.id.partition(":")[2])    # the group's key; the label is words
        return (key, None) if key is not None else None
    return None


def open_on(panel, home) -> None:
    """Show `home`'s section in the pane (`Panel.page`, `ui_pane.show`) with its item
    selected there."""
    key, sel = home
    if sel is not None:
        sel(panel)
    ui_pane.show(panel, key)


KIND_ICONS = {           # a node's kind as an icon, in the tag after its name (Lucide's names)
    "source": "keyboard", "lfo": "waves", "env": "chart_spline",
    "seq": "list_music", "modifier": "square_function", "macro": "sliders_horizontal",
    "group": "boxes", "output": "monitor", "channel": "film",
}
PICTURE_ICON = "image"   # a render node no section's icon says more of
SHAPE_ICON = "shapes"    # the shape node, whose panel is its own
KIND_TIP = "This node's kind: {kind}"
KIND_GAP = 8.0           # px a name keeps from the kind's tag on its row


def kind_icon(n: graphmodel.VNode) -> str:
    """The icon that says what kind of node `n` is: its kind's
    (`KIND_ICONS`); a controller's by what it is (`DESK_ICONS`); a render
    node's its section's own (an effect's is FX's), the shape's `SHAPE_ICON`,
    a picture where it has no section. Pure: no imgui."""
    from . import ui_switcher
    if n.kind == "device":
        return DESK_ICONS.get(getattr(n.ref, "kind", ""), DESK_ICON)
    if n.kind == "render":
        if graphmodel.is_a(n.ref, "Shape"):
            return SHAPE_ICON
        home = home_page(n)
        return ui_switcher.ICONS.get(home[0], PICTURE_ICON) if home else PICTURE_ICON
    return KIND_ICONS.get(n.kind, PICTURE_ICON)


def _name_line(panel, n: graphmodel.VNode, name: str, about: str = "") -> None:
    """The selected node's name, and at the row's right edge the chip its
    controllers sit behind (`_desk_chip`, where one can be pointed at it; the
    map of each one on it under the row, `_desk_words`) and its kind as a
    tag (`ui.tag`: the kind's icon, `kind_icon`, and its word, in the hue of
    the node's title band on the canvas, `node_hue`) — and, for a node whose
    controls live on a section (`home_page`), the name as a breadcrumb from
    it: "seq › env 1", the section a link that opens it with the node
    selected there ("open on <page>", its hover). `name` "": the row's
    right edge alone, for a node whose editor names it. `about` is the node's
    description, behind a mark after the name."""
    home = home_page(n)
    if home is not None:
        if ui.crumb(f"{home[0]}##graph.side.open"):
            open_on(panel, home)
        if imgui.is_item_hovered():
            ui.tooltip(f"open on {home[0]}\n{OPEN_TIP}")
        if name:
            ui.crumb_tail(name)
    elif name:
        imgui.text(name)
    else:
        imgui.dummy(imgui.ImVec2(0, imgui.get_text_line_height()))
    if about:
        imgui.same_line()
        ui.info_mark(about)
    # the controllers' chip and the kind, at the row's right edge — under the
    # name where it runs that far
    nd = _pointing(panel, n)
    w = ui.tag_w(n.kind)
    if nd is not None:
        w += ui.word_chip_w(DESKS_LABEL, _desk_face(desks_here(nd, n.id))[1], slim=True) + DESKS_GAP
    right = imgui.get_cursor_screen_pos().x + imgui.get_content_region_avail().x
    if imgui.get_item_rect_max().x + KIND_GAP + w <= right:
        ui.flush_right(w)
    else:
        imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + imgui.get_content_region_avail().x - w)
    if nd is not None:
        _desk_chip(panel, nd, n)
        imgui.same_line(0, DESKS_GAP)
    ui.tag(kind_icon(n), n.kind, KIND_TIP.format(kind=n.kind), node_hue(n))
    if nd is not None:
        _desk_words(panel, nd, n)
    ui_routing.listens_block(panel, {p.param for p in n.ports if p.param})


def switch_feeds(view: graphmodel.View, n: graphmodel.VNode) -> list[str | None]:
    """What feeds each of switch node `n`'s inputs, in1 … in8: the label
    of the node its render cable comes from (`media.c`, `acid.2`), None
    for an input nothing is wired to."""
    pins = side_words(n).inputs
    ports = {pin: k for k, pin in enumerate(pins)}
    out: list[str | None] = [None] * len(pins)
    for c in view.cables:
        k = ports.get(c.dst_port) if c.kind == "render" else None
        if k is None:
            continue
        hit = view.owner(c.src_port)
        out[k] = hit[0].label if hit is not None else c.src_port.partition(":")[2]
    return out


def switch_chips(feeds: list[str | None]) -> list[tuple[int, str, str]]:
    """The switch block's chips as (pick, label, hover): off, then
    ``k · <what feeds in<k>>`` (``—`` for nothing)."""
    chips = [(0, "off", "off: the faces show the pattern, a composite's under the ground")]
    for k, feed in enumerate(feeds, 1):
        tip = (f"in{k}: {feed}" if feed else
               f"in{k}: nothing wired — picked, the faces show the pattern, "
               "a composite's under the ground")
        chips.append((k, f"{k} · {feed or '—'}", tip))
    return chips


def _scene_links(panel, view: graphmodel.View, title: str, names: list[str], empty: str) -> None:
    """One row of a scene's panel: `title`, then a chip per node in `names`
    that selects it on the canvas, by its title there, or `empty` in words."""
    ui._micro(title)
    if not names:
        imgui.text_disabled(empty)
        return
    for i, name in enumerate(names):
        if i:
            imgui.same_line()
        drawn = view.node(f"render:{name}")
        label = drawn.label if drawn is not None else name
        if ui.lit_chip(f"{label}##graph.side.scene.{title}.{name}", False):
            select_node(panel, name)
        if imgui.is_item_hovered():
            ui.tooltip(f"Select {name}")


def _scene_block(panel, view: graphmodel.View, name: str) -> None:
    """Scene `name`'s side panel: the nodes drawn in it, the camera it is
    seen through and the nodes its picture goes into, each a chip that
    selects that node."""
    drawn, seen, onward = graphmodel.scene_links(view.wires, name)
    imgui.spacing()
    _scene_links(panel, view, graphmodel.SCENE_DRAWS, drawn, graphmodel.SCENE_DRAWS_NOTHING)
    imgui.spacing()
    _scene_links(panel, view, graphmodel.SCENE_SEEN_THROUGH, seen, graphmodel.SCENE_NO_CAMERA)
    imgui.spacing()
    _scene_links(panel, view, graphmodel.SCENE_GOES_TO, onward, graphmodel.SCENE_GOES_NOWHERE)


def _switch_block(panel, view: graphmodel.View, n: graphmodel.VNode) -> None:
    """A switch's control by mouse: `off` on
    its own line, then the eight inputs two to a line, each named by what
    feeds it and fitted to its chip, the pick lit; an unwired input faint
    but still a pick. A click is the param's ``set`` (as its combo's), one
    undo step. Its `select` row follows with the
    other rows."""
    pid = side_words(n).switch
    v = panel._view_of(pid) if pid else None
    if v is None or v.placeholder:
        return                          # none, or its choices not heard yet
    try:
        cur = int(v.value)
    except (TypeError, ValueError):
        cur = 0
    feeds = switch_feeds(view, n)
    gap = imgui.get_style().item_spacing.x
    w = max((imgui.get_content_region_avail().x - gap) / 2, 40.0)
    pad = 2 * ui.CHIP_PAD.x
    imgui.separator()
    for k, label, tip in switch_chips(feeds):
        if k == 0:
            size = imgui.ImVec2(2 * w + gap, 0)
        else:
            size = imgui.ImVec2(w, 0)
            if k % 2 == 0:
                imgui.same_line()
        unwired = k > 0 and feeds[k - 1] is None
        text = ui.fit_text(label, size.x - pad)
        if ui.lit_chip(f"{text}##graph.side.{n.ref.name}.{k}", cur == k,
                       UNWIRED if unwired else None, size):
            panel._set(v, {"choice": v.names[k]}, label=f"{pid} {k}")
        if imgui.is_item_hovered():
            ui.tooltip(tip)


CLOUD_DEVICE_LABEL = "Cloud device"
CLOUD_DEVICE_KEY = "graph.side.cloud.device"
CLOUD_DEVICE_TIP = ("The device this cloud draws: one of this Mac's cloud devices, or none. "
                    "Nothing is picked when a device connects.")
CLOUD_DEVICE_ABSENT = "{role} (not on this Mac)"


def cloud_device_names(roles: list[str], listed: list[str]) -> list[str]:
    """A cloud's device roles (`NodeWords.devices`) as the pick's rows: a role, one
    the registry does not have said so, and "none" for no device."""
    return [(role if role in listed else CLOUD_DEVICE_ABSENT.format(role=role)) if role
            else "none" for role in roles]


def side_ask(panel, view: graphmodel.View | None, cmd: Command, label: str,
             then: Callable[[dict], object] | None = None) -> ui_client.Asked:
    """`cmd`, a graph verb, queued under `view`'s graph epoch, one undo
    step; heard: a refusal said on the status line in the engine's words, a
    landing's words the status line, its result handed to `then`. Comes to
    the refusal, or None."""
    st = _state(panel)
    client = ui_client.of(panel)
    if client is None:
        _note(st, graphmodel.NO_LIBRARY)
        return ui_client.Asked.now(graphmodel.NO_LIBRARY)

    def heard(reply) -> str | None:
        if not reply.ok:
            why = reply.refusal.words if reply.refusal is not None else graphmodel.NO_LIBRARY
            _note(st, why)
            return why
        res = reply.results[0] if reply.results else {}
        _note(st, None)
        st["said"] = res.get("said", "")
        if then is not None:
            then(res)
        return None
    return client.ask(cmd, label=label, epoch=view.epoch if view is not None else None, heard=heard)


def _cloud_device_row(panel, view: graphmodel.View, n: graphmodel.VNode) -> None:
    """A point cloud's device in the side pane, over its params: the pick its
    node's menu has (device; the read's, `NodeWords.devices`), the graph verb
    ``cloud_device``, one undo step."""
    words = side_words(n)
    name = n.id.partition(":")[2]
    if not words.devices or not name:
        return
    roles = list(words.devices)
    cur = roles.index(words.device) if words.device in roles else len(roles) - 1
    k = ui_kit.begin(panel)
    x, y, w, _ = ui_kit.block(0.0)
    h = ui_fields.labelled_choice_h()
    with ui_kit.mod("uictx").chrome(k):
        got = ui_fields.labelled_choice(
            panel, k, CLOUD_DEVICE_KEY, (x, y, w, h), CLOUD_DEVICE_LABEL,
            cloud_device_names(roles, list(words.listed)), cur, CLOUD_DEVICE_TIP)
    ui_kit.end_block((x, y, w, h + ui_kit.mod("tokens").SPACE[3]))
    if got is not None:
        side_ask(panel, view, Command("cloud_device", name, {"device": roles[got]}),
                 f"{name} device {roles[got] or 'none'}")


def _route_row(panel, view: graphmodel.View, c: graphmodel.VCable) -> None:
    """A cable in the side pane: a route as its route row (`ui_routing._row`,
    the routing read's — its × the ``unroute`` verb, one undo step); anything
    else, or a route the read no longer has, in words."""
    if c.kind == "route" and c.ref is not None:
        r = c.ref
        kill = ui_routing._row(panel, graphmodel.row_key(r), 0)
        if kill is not None:
            if kill:
                args = {"source": r.source, "op": r.op, "enabled": bool(r.enabled)}
                ui_routing.edit(panel, Command("unroute", r.target, args),
                                label=f"delete route {r.source} → {r.target}")
            return
    if view is not None:                        # else GRAPH's view not heard yet: nothing to say
        imgui.text_wrapped(cable_tip(view, c))


def route_rows(panel, rows) -> None:
    """Routes `rows` as the side pane lists a bundle's: each
    its route row (`ui_routing._row`), under its own id, the source
    combo's list built once for the lot (asked once, not a row)."""
    if ui_client.of(panel) is None:
        return
    rst = ui_routing._state(panel)
    rst["sources"] = ui_routing._sources(panel) if rows else None
    view = _state(panel)["view"]
    try:
        for i, b in enumerate(rows):
            imgui.push_id(f"rows{i}")
            if i:
                imgui.separator()
            _route_row(panel, view, graphmodel.VCable("", "", "", ref=b, kind="route"))
            imgui.pop_id()
    finally:
        rst["sources"] = None                   # this draw's only


def timing_line(panel) -> str:
    """The SYSTEM page's line for this page: its draw's median over the
    last draws, in ms — "" until it has been drawn."""
    st = panel.__dict__.get(STATE)
    times = sorted(st["times"]) if st else []
    if not times:
        return ""
    v = st["view"]
    size = f"  ({len(v.nodes)} nodes, {len(v.cables)} cables)" if v is not None else ""
    return f"graph draw: {times[len(times) // 2] * 1000:.2f} ms median{size}"


# ---------------------------------------------------------------- editing
#
# The page's edits, as plain functions over the panel (the tests drive
# these, as tests/panel/test_replace_keep_modal.py drives the rows'). A
# cable's is a cable verb sent to the engine (`cable_send`: one command, its
# own undo step, refused in the edit layer's words on the status line); a question
# it asks (Replace / Keep, a pair's overlap) is the engine's, drawn by
# the Replace / Keep modal (`ui_routing.modal`). A node's is a node verb
# (`_node_said`). The canvas's gestures below call them; `CREATE` /
# `DELETE` are the dispatch by type.

EDIT_HINT = ("drag pin to pin: a cable  ·  drop a node on a lit cable: into it "
             "(⌘-drag one already wired)  ·  Option-drag: select cables  ·  "
             "right-click: Learn, insert, add (A: add here)  ·  Delete: the selection")
MENU = "##graph.menu"
REFUSED_RGB = (1.0, 0.45, 0.35, 1.0)       # ui.WARN: a drag the table would refuse


def _kinect_pane(panel, n: graphmodel.VNode) -> bool:
    """The pane of the Kinect device node `n` stands for, drawn, when it has a
    sensor's controls (`ui_kinect.is_kinect_node`: a disabled entry has
    none) and a listed Kinect has its role; False: the node's pane is
    another's. Nothing is drawn while the read is on its way."""
    client = ui_client.of(panel)
    kind = getattr(n.ref, "kind", "")
    if client is None or kind not in KINECT_PANES or not ui_kinect.is_kinect_node(n, kind):
        return False
    role = getattr(n.ref, "role", "")
    seen = client.kinect(role)
    if seen:
        KINECT_PANES[kind].body(panel, role, seen)
    return seen is not None


class Refused(str):
    """A cable verb the engine refused, in its words."""


def cable_send(panel, command: Command, label: str = "") -> ui_client.Asked:
    """`command`, a cable verb (`connect`, `disconnect`, `insert_modifier`,
    `put_onto`, `depth`), queued — one naming a cable by id under the
    epoch the page's view was read at (a ``connect`` names pins, which hold
    across epochs, and is sent from any page's param menu). What comes of
    it: its result (`said`, or the `question` it asked, which the panel's
    modal draws), or `Refused` with the engine's words, said on the status line.
    What a landed picture cable says is the status line; a pair's step row,
    which is the meta controller's, says where its undo is on the status line.
    None with no client."""
    st = _state(panel)
    client = ui_client.of(panel)
    if client is None:
        return ui_client.Asked.now(None)
    epoch = None if command.verb == "connect" else getattr(st.get("view"), "epoch", None)

    def heard(reply):
        if not reply.ok:
            why = Refused(reply.refusal.words if reply.refusal is not None else "")
            _note(st, why)
            return why
        got = reply.results[0] if reply.results else {}
        _note(st, None)
        if "question" not in got:
            st["said"] = got.get("said", "")
        if got.get("note"):
            ui_routing.say_pair(panel, got["note"])
        return got
    return client.ask(command, label=label, epoch=epoch, heard=heard)




def _name(view: graphmodel.View | None, pin: str) -> str:
    hit = view.owner(pin) if view is not None else None
    if hit is None or hit[1] is None:
        return pin.partition(":")[2] or pin
    return hit[1].param or hit[1].addr or f"{hit[0].label} {hit[1].name}"


def connect(panel, a: str, b: str, *, named: bool = False) -> ui_client.Asked:
    """A cable dragged from pin `a` to pin `b` (either order): a route, a
    setter row, a macro's subscriber, a modifier's input, a cable's end
    moved, or a picture wired (``connect``, `cable_send`). `named`: an
    idle macro at `a` is named first, in the same step."""
    view = _state(panel).get("view")
    src, dst = (b, a) if graphmodel.is_output(b) and not graphmodel.is_output(a) else (a, b)
    args = {"from": a, **({"named": True} if named else {})}
    return cable_send(panel, Command("connect", b, args),
                      f"connect {_name(view, src)} → {_name(view, dst)}")


def disconnect(panel, cable: graphmodel.VCable) -> ui_client.Asked:
    """Delete a cable (``disconnect``): a route and its depth subscribers, a
    loadable patch desk row, a subscriber, a modifier's input, a picture's wire."""
    return cable_send(panel, Command("disconnect", cable.id), f"delete cable {cable.id}")


def insert_modifier(panel, cable: graphmodel.VCable, kind: str) -> ui_client.Asked:
    """A modifier (`kind`, or an existing one's id) into `cable` (``insert_modifier``)."""
    return cable_send(panel, Command("insert_modifier", cable.id, {"kind": kind}),
                      f"insert {kind} into {cable.id}")


def _place_new(panel, nid: str, at) -> None:
    """A node the picker made or brought on: revealed (`reveal_node`) and,
    when the picker opened at a point, put there on this panel, over the
    loadable patch's map (modifiers and macros are the loadable patch's; a
    node the engine laid as it made it, `add_node`'s ``laid``, is not put
    here) — and picked up (`pick_up`) when that point is the add menu's
    (`InHand`)."""
    reveal_node(_state(panel), nid)
    pm = _maps(panel)[0]
    pre, _ = _layouts(panel)
    placed = pre is not None and pre.get(nid) is not None
    # (in hand, a node that has a place keeps it until it is put down)
    if at and pm is not None and not (placed and isinstance(at, InHand)):
        px, py = panned(_state(panel))          # the menu's point is the panned canvas's
        own_layout(panel).put(pm, nid, [round(at[0] - px), round(at[1] - py)])
    if isinstance(at, InHand):
        pick_up(panel, [nid])




# ---- a node in hand ----
#
# What the add menu makes is not put anywhere: it is in the hand, its centre
# under the pointer, until a click puts it down — on a cable, spliced, exactly
# as a drag let go there would be.

class InHand(tuple):
    """A canvas point that says what lands there is picked up (`pick_up`):
    the point the add menu hands its rows. Any other point is a place, and
    what lands there stays."""


CARRY_WORDS = ("let go", "click")       # a drag's tip, said for a node in hand
CARRY_TIP = "click: put {node} down (on a cable: spliced in)"


def pick_up(panel, ids: list[str]) -> None:
    """Canvas nodes `ids` in hand from the next frame (`_carry`): they
    follow the pointer, the centre of their boxes under it, until a click
    on the canvas puts them down (`_carry_drop`). Nodes already in hand are
    put down where they are first."""
    st = _state(panel)
    put_down(panel, st)
    st["carry"] = {"ids": list(ids), "at": {}, "armed": False, "of": _hand_of(panel)}


def _hand_of(panel) -> tuple:
    """What a hand belongs to: the deck the panel is on and the layout map
    of the patch loaded on it (a load makes a new map). Node ids repeat
    across both (every deck has channel a), so a hand is only ever carried
    or put down where it was picked up."""
    client = ui_client.of(panel)
    pm = _maps(panel)[0]
    return (client.deck_number() if client is not None else None,
            *((pm.token, pm.serial) if pm is not None else (None, None)))


def _same_hand(panel, held: dict) -> bool:
    of, now = held["of"], _hand_of(panel)
    return of == now


def put_down(panel, st: dict) -> None:
    """The nodes in hand left where they are, on this panel (`_put`, in
    layout units), and the hand empty. A hand picked up on another deck or
    patch is emptied and nothing written."""
    held, st["carry"] = st.get("carry"), None
    view = st.get("view")
    if held is None or view is None or not _same_hand(panel, held):
        return
    for nid, xy in held["at"].items():
        n = view.node(nid)
        if n is not None:
            _put(panel, n, xy)


def _carry(panel, st: dict, view: graphmodel.View) -> None:
    """Where each node in hand sits this frame (`st["carry"]["at"]`, layout
    units, read by `_place`): the pointer at the centre of the box round
    them all, so a run made together keeps its shape — a folded group's
    members by their group's node, which sits at their top-left. Inside the
    editor, before the nodes are placed. A node no longer in the view (an
    undo took it) leaves the hand, and all of it does when the panel is on
    another deck or patch than it was picked up on."""
    held = st.get("carry")
    if held is None:
        return
    if not _same_hand(panel, held):
        st["carry"] = None
        return
    px, py = panned(st)
    fold = graphmodel.folded(view)
    at, boxes, groups = {}, [], {}
    maps = _layouts(panel)
    for nid in held["ids"]:
        n = view.node(nid)
        if n is None or not (nid in fold or drawn_node(st, n)):
            continue
        # (where it was laid when it was made, a place the canvas gave it
        # included: a run's shape)
        x, y = _laid(panel, st, nid, maps) or (0.0, 0.0)
        at[nid] = (float(x), float(y))
        if nid in fold:
            groups.setdefault(fold[nid].id, []).append(at[nid])
        else:
            boxes.append((*at[nid], *_size(st, nid)))
    for gid, pts in groups.items():
        boxes.append((min(p[0] for p in pts), min(p[1] for p in pts), *_size(st, gid)))
    if not boxes:
        st["carry"] = None
        return
    held["ids"] = list(at)
    if not imgui.is_mouse_pos_valid():         # no pointer: they wait where they are
        return
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    m = imgui.get_mouse_pos()                  # canvas units, inside the editor
    # one whole step for them all: the editor floors what it is given, so a
    # fraction would read back as a drag, and a step rounded per node would
    # creep them apart
    dx, dy = round(m.x - px - (x0 + x1) / 2), round(m.y - py - (y0 + y1) / 2)
    held["at"] = {nid: (float(round(x)) + dx, float(round(y)) + dy)
                  for nid, (x, y) in at.items()}


def _carry_drop(panel, st: dict, view: graphmodel.View) -> None:
    """While nodes are in hand, after they are drawn: one node alone lights
    the cable a click would put it on (`onto_plan`, as a drag does, its
    words said beside the pointer); a click on the canvas puts them down
    (`put_down`) and does what was lit (`drop_plan`); Esc puts them down
    and splices nothing. The click that picked the row is not that click:
    the hand is armed once the button is seen up. Nothing while a menu is
    open."""
    held = st.get("carry")
    if held is None or not held["at"] or _menu_up():
        return
    left = imgui.MouseButton_.left
    if not held["armed"]:
        held["armed"] = not imgui.is_mouse_down(left)
        return
    plan = None
    alone = view.node(held["ids"][0]) if len(held["ids"]) == 1 else None
    if alone is not None and drawn_node(st, alone):
        nid = alone.id
        k = ed.NodeId(_id(st, "n:" + nid))
        p, size = ed.get_node_position(k), ed.get_node_size(k)
        plan = onto_plan(panel, view, nid, (p.x + size.x / 2, p.y + size.y / 2),
                         (size.x, size.y), lift_held(), st.get("zoom", 1.0))
        words = drag_words(view, plan).replace(*CARRY_WORDS) if plan is not None else ""
        st["onto_lit"] = plan
        _drag_tip(words or CARRY_TIP.format(node=alone.label))
    if imgui.is_key_pressed(imgui.Key.escape, False):
        put_down(panel, st)
        return
    if not imgui.is_mouse_clicked(left):
        return
    ed.suspend()
    over = over_canvas(panel, st)              # (asked in screen pixels)
    ed.resume()
    if not over:
        return
    put_down(panel, st)
    if plan is not None:
        drop_plan(panel, view, plan)


# a new loadable patch's chain sits this far in from the view's top-left corner
IN_VIEW_MARGIN = (graphmodel.GAP, graphmodel.HEAD_H * 2)


def in_view(panel) -> tuple[float, float]:
    """Where a new loadable patch's chain goes (laid out where you are
    looking), in layout units: the canvas point at the GRAPH page's
    view's top-left corner, last drawn (`st["seen"]`; the canvas origin
    before the page has drawn), in by `IN_VIEW_MARGIN`, less the page's
    pan (`st["pan"]`: a stored position is drawn moved by it)."""
    st = _state(panel)
    sx, sy = st.get("seen") or (0.0, 0.0)
    px, py = panned(st)
    return (round(sx + IN_VIEW_MARGIN[0] - px), round(sy + IN_VIEW_MARGIN[1] - py))


def _value_added(panel, kind: str, of: str | None, at) -> ui_client.Asked:
    """A modifier, a voice or a macro the picker adds (`_add_node`): comes to
    its node id, or the refusal (a `Refused`, which the param menu's
    "Route from ▸" says on the status line too)."""
    def heard(answer: tuple[list[str], str | None]):
        made, why = answer
        if why is not None:
            return Refused(why)
        return made[0] if made else None
    return _add_node(panel, kind, of, at).then(heard)


def add_modifier(panel, kind: str, at=None) -> ui_client.Asked:
    """The picker's "+ modifier ▸ <kind>": a new node, placed at `at`. Its
    id, or the refusal."""
    return _value_added(panel, "modifier", kind, at)


def show_macro(panel, mid: str, at=None) -> ui_client.Asked:
    """The picker's "+ macro ▸ <n>": the macro onto the canvas (its label set).
    Comes to its id, or the refusal."""
    return _value_added(panel, "macro", mid, at)


def remove_node(panel, nid: str) -> ui_client.Asked:
    """Delete a node (the ``drop`` verb): a modifier, a macro, a render
    node, an LFO or an extra envelope (through its bank), one undo step that
    carries the marks (the node may be a group's member: its undo puts it
    back in its group). A lane envelope is refused in the engine's words.
    Comes to the refusal, or None."""
    st = _state(panel)

    def heard(answer: tuple[dict, str | None]) -> str | None:
        if answer[1] is None:                           # its reveal goes
            st.setdefault("revealed", set()).discard(nid)
        return answer[1]
    return _node_said(panel, st, Command("drop", nid)).then(heard)


def voice_refusal(panel, n, *, act: bool = False) -> str | None:
    """Why a bank voice's node may not be deleted (a lane envelope), in the
    engine's words (`PanelClient.node_menu`'s ``kept``), or None; `act`: as
    Delete is pressed, the answer waited for if not heard yet."""
    client = ui_client.of(panel)
    menu = client.node_menu(n.id, act=act) if client is not None and n is not None else None
    return (menu or {}).get("kept")


def _banks(panel, pid: str | None = None) -> dict:
    """The banks' voices and the macros as the engine lists them
    (`PanelClient.modulators`), marked where they land on `pid`; none
    without a client."""
    client = ui_client.of(panel)
    got = client.modulators(pid) if client is not None else None
    return got or {}


def add_refusal(panel, scheme: str) -> str | None:
    """Why the picker's "+ LFO" / "+ envelope" is greyed: no such bank, or
    the bank at its cap; None when one can be added."""
    got = _banks(panel).get(scheme)
    return got["refusal"] if got is not None else None


def add_voice(panel, scheme: str, at=None) -> ui_client.Asked:
    """The picker's "LFO" / "envelope": a new voice in its bank, one undo
    step, placed at `at` in the loadable patch's layout (a bank's membership
    is the loadable patch's). Comes to its node id, or the refusal at the cap."""
    return _value_added(panel, scheme, None, at)


# ---- the param menu's "Route from ▸" ----
#
# Not a Learn (a Learn arms and waits for a gesture, and an LFO makes
# none) but a submenu of its own in the one param menu (`Panel._ctx_learn`),
# so every page has it. One submenu per kind of source: **LFO ▸** and
# **envelope ▸** hold the bank's voices then a new one; **macro ▸** holds
# the meta controller's eight knobs by their labels. A voice pick is
# exactly the cable a drag on this page makes: the voice's ``out:`` pin
# into the param's ``mod`` stub, a ``connect`` (`cable_send`), refused in
# the edit layer's words, asking the engine's Replace / Keep where the param
# is performed, its undo step named as `connect` names it; "new" is a
# ``connect`` from a new voice of the bank, one step. A macro pick is the
# macro's ``bus:`` pin into the param's ``base`` stub — a base subscriber
# (`Edit.subscribe`, from where the param sits to its fader's end,
# `routing.base_sub`) — on a param a base subscriber may name
# (`routing.base_refusal`: a persisted patch param, never a macro),
# whether or not a lane may drive it; an idle macro picked gets its label
# first (``connect``'s ``named``, as the canvas's picker gives it), in the
# same undo step.

ROUTE_FROM = "Route from"
NEW_VOICE = "new {what}"
MACRO = "macro"
# the submenus, in order, and their titles
SECTIONS = (*graphmodel.BANK_SCHEMES, MACRO)
SECTION_WORDS = {**{s: graphmodel.BANK_WORDS[s][0] for s in graphmodel.BANK_SCHEMES},
                 MACRO: "macro"}




def _bank_items(banks: dict, scheme: str) -> list[tuple]:
    got = banks.get(scheme) or {"voices": [], "refusal": None}
    items = [(v["label"], v["pin"], v["on"], None) for v in got["voices"]]
    why = got["refusal"]
    items.append((why or NEW_VOICE.format(what=graphmodel.BANK_WORDS[scheme][0]),
                  scheme, False, why))
    return items


def route_from_items(panel, p) -> dict[str, list[tuple]] | None:
    """The submenus for the real param `p`, ``{section: items}`` in
    `SECTIONS`' order with only the sections offered, or None when none
    is (no client; a trigger). "lfo" and "env" come on a param a lane
    may drive (`ui_routing.route_target`: modulatable, no meta param); "macro" on one a
    base subscriber may name (the params read's ``base`` rule) where the deck has macros.
    Each item is ``(label, pin, checked, why)``: a voice or a macro by its
    label and its ``out:`` / ``bus:`` pin, checked when it already lands
    on `p` (a route from the voice; a base subscriber of the macro), as the
    modulators read marks them (`PanelClient.modulators`); then, in a bank's
    section, one ``(label, scheme, False, why)`` for its "new" item, `why`
    the refusal words that grey it (the bank full, no bank), else None."""
    client = ui_client.of(panel)
    if client is None or p is None or p.kind in (Kind.TRIGGER, Kind.TEXT):
        return None
    banks = _banks(panel, p.id)
    out: dict[str, list[tuple]] = {}
    if ui_routing.route_target(p):
        for scheme in graphmodel.BANK_SCHEMES:
            out[scheme] = _bank_items(banks, scheme)
    macros = banks.get("macros") or []
    if macros and client.params("base", ids=[p.id]):
        out[MACRO] = [(m["label"], f"bus:{m['id']}", m["on"], None) for m in macros]
    return out or None


def _say_refusal(panel, res):
    """A refusal said on the status line twice over: GRAPH's standing warning
    (the verb put it there, `says`) and the panel's own (`PanelClient.warn`),
    which counts each saying, so the same refusal again shows again."""
    if isinstance(res, Refused):
        client = ui_client.of(panel)
        if client is not None:
            client.warn(str(res))
    return res


def route_from(panel, src: str, pid: str) -> ui_client.Asked:
    """The cable `src` → `pid`, as a drag on the page makes it (`connect`):
    a voice's ``out:`` pin into the ``mod`` stub (a route), a macro's
    ``bus:`` pin into the ``base`` stub (a base subscriber; an idle macro
    named first, in the one step) — what comes of it is the result (naming
    the question where it asks), or the refusal said (`_say_refusal`)."""
    is_bus = graphmodel.pin_kind(src) == "bus"
    dst = f"{graphmodel.BASE if is_bus else graphmodel.MOD}:{pid}"
    return connect(panel, src, dst, named=is_bus).then(lambda got: _say_refusal(panel, got))


VOICE_WORDS = {"lfo": "LFO", "env": "envelope"}     # a bank's voice, as the picker names it


def route_from_new(panel, scheme: str, pid: str) -> ui_client.Asked:
    """"new LFO" / "new envelope": a new voice of the bank and its cable
    into `pid`'s ``mod`` stub (``connect`` with ``new``), one undo step
    under the picker's label, "add LFO"; the new node is revealed once it
    lands. What comes of it is the result, or the refusal said
    (`_say_refusal`)."""
    def heard(got):
        if isinstance(got, dict) and got.get("node"):
            _place_new(panel, got["node"], None)
        return _say_refusal(panel, got)
    return cable_send(panel, Command("connect", f"{graphmodel.MOD}:{pid}", {"new": scheme}),
                      f"add {VOICE_WORDS.get(scheme, scheme)}").then(heard)


def route_from_menu(panel, p, m: ui_menu.Menu) -> None:
    """Describe "Route from ▸" for the real param `p` in the open param
    menu (`Panel._ctx_learn`): one submenu per section offered
    (`route_from_items`) — LFO ▸, envelope ▸, macro ▸ — nothing where none
    is. A checked item already lands on `p`: a click on it does nothing."""
    sections = route_from_items(panel, p)
    if not sections:
        return
    with m.sub(ROUTE_FROM):
        for section, items in sections.items():
            with m.sub(SECTION_WORDS[section], id=f"route_from.{section}"):
                picks = [it for it in items if it[1] not in graphmodel.BANK_SCHEMES]
                for i, (label, pin, checked, _) in enumerate(picks):
                    m.item(label,
                           (lambda pin=pin: route_from(panel, pin, p.id))
                           if not checked else None,
                           id=f"route_from.{section}.{i}", checked=checked)
                news = items[len(picks):]
                if news:
                    m.sep()
                for label, scheme, _, why in news:
                    m.item(label,
                           (lambda scheme=scheme: route_from_new(panel, scheme, p.id))
                           if why is None else None,
                           id=f"route_from.new.{scheme}", enabled=why is None)


def dropped(panel, view: graphmodel.View, nid: str, centre, size=None,
            lift: bool = False, zoom: float = 1.0) -> ui_client.Asked:
    """A node let go at `centre` (canvas units; `size` its box): what
    `onto_plan` lights while it is dragged happens (`drop_plan`). A free
    picture node goes onto the brightest picture cable under it — the one
    through its box nearest its centre (`Edit.place_node`, one undo step)
    — the cable's picture into its inlet, its picture on into the port
    the cable fed; one with several inlets asks which first; a source
    takes the cable over; a free modifier goes onto the brightest route or
    input (`insert_modifier`). A node already wired is only moved when
    `lift` (⌘ held as it is let go): out of its place, the
    wires either side of it closed over it, onto the cable — reordering
    the run; without ⌘ a drag only moves it on the canvas. Two cables as
    near as each other: a chooser opens (`st["onto"]`, `put_onto`) and
    nothing changes until one is picked. Comes to the cable it went into,
    or None. `zoom` (canvas units a screen px) grows how near is near:
    `ui_graph_layout.drop_reach`."""
    plan = onto_plan(panel, view, nid, centre, size, lift, zoom)
    return ui_client.Asked.now(None) if plan is None else drop_plan(panel, view, plan)


def drop_plan(panel, view: graphmodel.View, plan: dict) -> ui_client.Asked:
    """What `plan` (`onto_plan`'s) said letting go does, done: the chooser
    for a tie, else the node onto its best cable (`put_onto`); nothing
    with nothing lit. Comes to the cable it went into, or None."""
    nid = plan["node"]
    if plan["best"] is None:
        return ui_client.Asked.now(None)
    if plan["tie"]:
        _state(panel)["onto"] = {"node": nid, "cables": plan["tie"], "open": True}
        return ui_client.Asked.now(None)
    c = next((x for x in view.cables if x.id == plan["best"]), None)
    return ui_client.Asked.now(None) if c is None else put_onto(panel, view, nid, c)


ONTO_TIE = 1.0          # canvas units: two cables this near each other's distance are a tie
PICTURE_ON_VALUE = graphmodel.PICTURE_ON_VALUE
MOD_ON_PICTURE = "a modifier goes onto a route or a modifier's input, not a picture cable"


def _said_of(n: graphmodel.VNode) -> graphmodel.NodeWords:
    """What the read says of node `n` (`VNode.words`); nothing said of a
    node a client's read did not make."""
    return n.words if n.words is not None else graphmodel.NodeWords()


def _cold(panel, st: dict, view: graphmodel.View, n: graphmodel.VNode,
          never: str | None) -> set[str]:
    """The cables dragged node `n` could never go onto, wherever it is let
    go (drawn undimmed while it is dragged, `_cable`): for a
    picture node every value cable and every render
    cable the engine says no node goes onto (`PanelClient.onto_refusals`:
    the meta controller's bus, a mask, a depth, a pin's);
    for a node that never splices (`never`) or a modifier, every render
    cable, and for a modifier every cable with no source
    to take. Kept across the drag's frames while the view and the node
    hold (`st["onto_cold"]`): the refusals are asked once, not a frame."""
    key = (id(view), n.id, len(view.cables))
    held = st.get("onto_cold")
    if held is not None and held[0] == key:
        return held[1]
    cold: set[str] = set()
    refused = onto_refusals(panel) if n.kind in graphmodel.FRAME_VKINDS and never is None else {}
    for c in view.cables:
        if n.kind == "modifier":
            if c.kind in ("render", graphmodel.NODE_MODE) or not c.addr:
                cold.add(c.id)
        elif c.kind != "render" or never is not None or c.id in refused:
            cold.add(c.id)
    st["onto_cold"] = (key, cold)
    return cold


def onto_refusals(panel) -> dict[str, str]:
    """The picture cables of the page's view no node may be dropped onto,
    by id, with why (`PanelClient.onto_refusals`), read once while the view holds."""
    st = _state(panel)
    view = st.get("view")
    key = (id(view), getattr(view, "epoch", None))
    held = st.get("onto_why")
    if held is not None and held[0] == key:
        return held[1]
    client = ui_client.of(panel)
    got = client.onto_refusals() if client is not None else {}
    if got is None:
        return {}                       # not heard yet: nothing kept, asked again next frame
    st["onto_why"] = (key, got)
    return got


def onto_plan(panel, view: graphmodel.View, nid: str, centre, size=None,
              lift: bool = False, zoom: float = 1.0) -> dict | None:
    """What letting node `nid` (its box `size`) go at `centre` would do — what the drag
    lights (`_drag_preview`) and what the drop does (`drop_plan`), so the two
    never disagree. None: a node no drop moves (not a picture node or a
    modifier, a wired modifier). Else ``{"node", "hot", "lift", "lit",
    "best", "tie", "refused", "hint", "cold", "ask", "source"}``: `hot`,
    whether a drop can do anything (a free node, or a wired one with ⌘:
    the cables that could take it dim around it while it is dragged); the
    cables it may go onto through its box, nearest its centre first
    (`lit`), the one it will (`best`), the cables as near as that one when
    there are two or more (`tie`: the chooser's), the cables under it it
    may not go onto with why (`refused`: a value cable, a bus cable,
    a mask; or every cable, for a node
    that never splices — a geometry, a matte, a window), the cables it
    could never go onto wherever it is (`cold`: drawn undimmed); `lift`, a
    wired node lifted with ⌘; `ask`, the inlets the drop will ask between
    (a composite's, a switch's); `source`, a node that takes the cable
    over (a channel). `hint`: a wired node dragged without ⌘ — ``"over"``
    a cable it could go onto, else ``"away"`` (the drag says to hold ⌘
    either way)."""
    n = view.node(nid)
    if n is None:
        return None
    st = _state(panel)
    pins = st["pin_xy"]
    mine = view.cables_of(nid)
    near = ui_graph_layout.drop_reach(zoom)           # never under NEAR screen px zoomed out
    plan = {"node": nid, "hot": not mine or lift, "lift": False, "lit": [], "best": None,
            "tie": [], "refused": {}, "hint": "", "cold": set(), "ask": (), "source": False}
    kinds = graphmodel.CABLE_KINDS               # every cable: the wrong ones refused in words
    # where each wire drawn alone runs: a collapsed end is its node's stub
    ends = {c.id: (a, b) for c, a, b in _wiring(st, view)[0]}
    if n.kind in graphmodel.FRAME_VKINDS:
        words = _said_of(n)
        never = words.never or None
        cold = _cold(panel, st, view, n, never)
        whys = onto_refusals(panel) if never is None and cold else {}
        ok, refused = [], {}
        for d, c in ui_graph_layout.cables_near(view, pins, centre, near, kinds=kinds,
                                          skip={nid}, size=size, curves=st.get("curves"), ends=ends):
            if c.kind != "render":
                refused[c.id] = never or PICTURE_ON_VALUE.format(node=n.label)
            elif c.id in cold:
                refused[c.id] = never or whys.get(c.id, "")
            else:
                ok.append((d, c))
        plan["ask"] = words.asks
        plan["source"] = words.source
    elif n.kind == "modifier" and not mine:     # (a wired modifier is not lifted)
        never = None
        cold = _cold(panel, st, view, n, None)
        ok, refused = [], {}
        # (only a cable with a source to take: `insert_modifier`'s rule)
        for d, c in ui_graph_layout.cables_near(view, pins, centre, near, kinds=kinds,
                                          skip=(nid,), size=size, curves=st.get("curves"), ends=ends):
            if c.kind == "render":
                refused[c.id] = MOD_ON_PICTURE
            elif c.kind in ("route", "input") and c.addr:
                ok.append((d, c))
    else:
        return None
    plan["cold"] = cold
    plan["refused"] = refused
    if never is not None:                       # a node that never splices: said, never hot
        plan["hot"] = False
        return plan
    if mine and not lift:
        plan["hint"] = "over" if ok else "away"
        return plan
    plan["lit"] = [c.id for _, c in ok]
    if ok:
        plan["best"] = ok[0][1].id
        tie = [c.id for d, c in ok if d - ok[0][0] < ONTO_TIE]
        plan["tie"] = tie if len(tie) > 1 else []
    plan["lift"] = bool(mine)
    return plan


def lift_held() -> bool:
    """⌘ (or Ctrl) held: a wired node's drag lifts it out of its chain."""
    io = imgui.get_io()
    return bool(io.key_ctrl or io.key_super)


ONTO_TIP = "let go: {node} onto {cable}"
LIFT_ONTO_TIP = "let go: {node} out of its chain, onto {cable}"
ASK_TIP = ", then pick {choices}"
TAKE_TIP = "let go: {node} feeds {dst} instead of {src}"
LIFT_TAKE_TIP = "let go: {node} out of its place, feeds {dst} instead of {src}"
ONTO_TIE_TIP = "let go: pick which cable {node} goes onto"
LIFT_HINT = "hold ⌘ to move {node} out of its chain and onto this cable"
LIFT_AWAY = "hold ⌘ to lift {node} out of its chain, then let go on a cable"


def drag_words(view: graphmodel.View, plan: dict) -> str:
    """What the drag's tooltip says for `plan` (`onto_plan`): what letting
    go does — onto which cable, then which inlet it will ask (a
    composite: "then pick under or over"), or which port a source takes
    over — or, with nothing lit, the nearest refusal's words."""
    n = view.node(plan["node"])
    node = n.label if n is not None else plan["node"]
    if plan["hint"]:
        return (LIFT_HINT if plan["hint"] == "over" else LIFT_AWAY).format(node=node)
    if plan["tie"]:
        return ONTO_TIE_TIP.format(node=node)
    if plan["best"] is not None:
        c = next((x for x in view.cables if x.id == plan["best"]), None)
        src, dst = graphmodel.onto_sides(view, c) if c is not None else (plan["best"], "")
        if plan.get("source"):
            return (LIFT_TAKE_TIP if plan["lift"] else TAKE_TIP).format(node=node, src=src,
                                                                        dst=dst)
        words = (LIFT_ONTO_TIP if plan["lift"] else ONTO_TIP).format(node=node,
                                                                     cable=f"{src} → {dst}")
        if plan.get("ask"):
            words += ASK_TIP.format(choices=graphmodel.choices_words(plan["ask"]))
        return words
    return next(iter(plan["refused"].values()), "")


def _drag_preview(panel, st: dict, view: graphmodel.View) -> None:
    """While one picture or modifier node is dragged: what letting it go
    would do (`onto_plan`), kept in `st["onto_lit"]` for the cables drawn
    this frame and in `st["press_plan"]` for the release (`_moved` acts on
    the last plan lit, so the glow and the drop never disagree: the
    editor's node position snaps to its grid, the pointer's does not),
    and its words said beside the pointer.
    The node is the one the mouse went down on (`st["press"]`), where it
    is now its place then plus how far the pointer has come — never a
    guess from which positions changed. Nothing while several selected
    nodes move together."""
    st["onto_lit"] = None
    left = imgui.MouseButton_.left
    if imgui.is_mouse_clicked(left):
        st["press"] = _pressed(st, view)
        st["press_plan"] = None
    press = st.get("press")
    if (press is None or not imgui.is_mouse_down(left)
            or not imgui.is_mouse_dragging(left) or _with_others(st, press[0])):
        return
    nid, (mx, my), (x0, y0) = press
    m = imgui.get_mouse_pos()                  # canvas units, inside the editor
    x, y = x0 + m.x - mx, y0 + m.y - my
    size = ed.get_node_size(ed.NodeId(_id(st, "n:" + nid)))
    plan = onto_plan(panel, view, nid, (x + size.x / 2, y + size.y / 2),
                     (size.x, size.y), lift_held(), st.get("zoom", 1.0))
    if plan is None:
        return
    st["onto_lit"] = plan
    st["press_plan"] = plan
    words = drag_words(view, plan)
    if words:
        _drag_tip(words)


def _pressed(st: dict, view: graphmodel.View):
    """The mouse just went down: on a picture node (any render-side node:
    `graphmodel.FRAME_VKINDS` — one that never splices is refused in words
    as it is dragged) or a modifier node (not on one of its pins — that is
    a cable's drag), ``(node id, the pointer, the node's place)``, both
    in canvas units; else None."""
    if ed.get_hovered_pin().id():
        return None
    name = st["names"].get(ed.get_hovered_node().id(), "")[2:]
    n = view.node(name) if name else None
    if n is None or not (n.kind == "modifier" or n.kind in graphmodel.FRAME_VKINDS):
        return None
    m = imgui.get_mouse_pos()
    p = ed.get_node_position(ed.NodeId(_id(st, "n:" + n.id)))
    return n.id, (m.x, m.y), (p.x, p.y)


def _with_others(st: dict, nid: str) -> bool:
    """Is node `nid` dragged with other selected nodes (a group move)?"""
    sel = ed.get_selected_nodes()
    k = _id(st, "n:" + nid)
    return len(sel) > 1 and any(x.id() == k for x in sel)


def put_onto(panel, view: graphmodel.View, nid: str, c: graphmodel.VCable,
             inlet: str | None = None) -> ui_client.Asked:
    """Node `nid` onto cable `c` (`dropped`'s, or the chooser's pick): a
    picture node through `Edit.place_node` — one with several inlets and
    no `inlet` picked yet opens the chooser for them (`st["onto"]` with
    `inlets`: "under", "over"; a switch's in1 … in8) and changes nothing
    until one is picked — a modifier `insert_modifier`. Comes to the
    cable, or None (asked, or refused: said on the status line)."""
    st = _state(panel)
    st["onto"] = None
    n = view.node(nid)
    if n is None:
        return ui_client.Asked.now(None)
    if n.kind in graphmodel.FRAME_VKINDS:
        # (the node's own name — an instance)
        name = n.id.partition(":")[2]
        ask = _said_of(n).asks
        if ask and inlet is None:
            st["onto"] = {"node": nid, "cables": [c.id], "inlets": ask, "open": True}
            return ui_client.Asked.now(None)
        args = {"node": name, **({"inlet": inlet} if inlet is not None else {})}
        src, dst = (getattr(c.ref, "src", c.src_port), getattr(c.ref, "dst", c.dst_port))
        return cable_send(panel, Command("put_onto", c.id, args), f"move {name} onto {src} → {dst}"
                          ).then(lambda res: None if res is None or isinstance(res, Refused) else c)
    return insert_modifier(panel, c, nid).then(
        lambda res: None if res is None or isinstance(res, Refused) else c)


def _onto_menu(panel, st: dict, view: graphmodel.View, m: ui_menu.Menu) -> None:
    """The chooser a node let go over several cables opens: one item per
    cable (`graphmodel.onto_words`), nearest first; picked, the node goes
    onto it (`put_onto`). Or the inlets of a node with
    several (`inlets`): one item per inlet, headed by which picture it
    takes; picked, the node goes onto the one cable with that inlet —
    or, from the cable menu's insert ▸ (`insert`), a new node of that
    kind is made and spliced there (`insert_node`)."""
    held = st["onto"]
    n = view.node(held["node"]) if held.get("node") else None
    inlets = held.get("inlets")
    if inlets:
        c = next((x for x in view.cables if x.id == held["cables"][0]), None)
        if c is None:
            st["onto"] = None
            return
        src, _ = graphmodel.onto_sides(view, c)
        what = n.label if n is not None else held.get("insert", ("node",))[0]
        m.heading(f"{what} onto {graphmodel.onto_words(view, c)}: which takes {src}?")
        for port in inlets:
            m.item(port, lambda port=port, c=c: _onto_inlet(panel, st, view, c, port),
                   id=f"onto.{port}")
        return
    m.heading(f"put {n.label if n is not None else held['node']} onto")
    for cid in held["cables"]:
        c = next((x for x in view.cables if x.id == cid), None)
        if c is not None:
            m.item(graphmodel.onto_words(view, c),
                   lambda c=c: put_onto(panel, view, held["node"], c), id=cid)


def _onto_inlet(panel, st: dict, view: graphmodel.View, c, port: str) -> None:
    """An inlet picked in the chooser: from the cable menu's
    insert ▸ a new node of that kind is made and spliced there, otherwise
    the held node goes onto that cable's inlet."""
    held = st["onto"] or {}
    if held.get("insert"):
        st["onto"] = None
        kind, file = held["insert"]
        insert_node(panel, c, kind, file, port, held.get("at"))
    else:
        put_onto(panel, view, held["node"], c, port)


EXTERNAL = "external"


def external(st: dict, view: graphmodel.View) -> list[graphmodel.VNode]:
    """The nodes the picker's **external ▸** offers: every node outside the
    patch (`VNode.outside`: the ones whose title wears the lock) with
    nothing in and nothing out that is not on the canvas, but a channel
    (the picker's media ▸ offers those)."""
    return [n for n in view.nodes if n.idle and n.kind != "channel"
            and n.outside and not drawn_node(st, n)]


def unused(st: dict, view: graphmodel.View, kind: str) -> list[graphmodel.VNode]:
    """The patch's own nodes of `kind` ("lfo", "env", the sequencer's) with
    nothing in and nothing out that are not on the canvas: what the picker
    lists beside "new" under that kind."""
    return [n for n in view.nodes if n.kind == kind and n.idle and not drawn_node(st, n)]


def bring_on(panel, n: graphmodel.VNode, at=None) -> None:
    """The picker's external ▸ <node>: the node drawn from now on
    (`reveal_node`) and, from the add menu, in hand (`InHand`); else
    selected and centred next frame — one of the loadable patch's put at
    `at`, the meta controller's laid by the layout (`VNode.home`).
    Nothing is made and nothing is wired."""
    if n.home == graphmodel.PATCH_SECTION:
        _place_new(panel, n.id, at)
    else:
        reveal_node(_state(panel), n.id)
    if isinstance(at, InHand):
        pick_up(panel, [n.id])
    else:
        select_id(panel, n.id)


def macros_free(panel, view: graphmodel.View) -> list[str]:
    """The macros the picker offers: the meta controller's knobs doing nothing yet (no
    label, no subscriber). Every macro is a node (its knob is modulatable),
    so picking one names it and brings it to where the picker opened."""
    client = ui_client.of(panel)
    return [] if client is None else [r["id"] for r in client.params("macro", free=True)]


# ---- the canvas's gestures ----

def connect_refusal(panel, view: graphmodel.View, a: str, b: str) -> str | None:
    """Why a cable from pin `a` to pin `b` would be refused, asked of the
    engine ``dry`` (`PanelClient.would`) each frame the drag holds the two
    pins over this view: its answer once it has come back, a frame or two
    after the drag reached them; None when it would land or ask, or until
    then."""
    client = ui_client.of(panel)
    if client is None:
        return "no router"
    return client.would(Command("connect", b, {"from": a}), epoch=getattr(view, "epoch", None)) or None


def _value_drag(panel, st: dict, view: graphmodel.View, a: str, b: str) -> None:
    """A drag between two value / trigger pins, held: the refusal's words
    in red while it would be refused; let go, `connect`."""
    why = connect_refusal(panel, view, a, b)
    if why is not None:
        _drag_tip(why)
        ed.reject_new_item(imgui.ImVec4(*REFUSED_RGB), 2.0)
    elif ed.accept_new_item(COLOURS[graphmodel.VALUE], 2.0):
        connect(panel, a, b)


def _drag_tip(text: str) -> None:
    ed.suspend()
    ui.tooltip(text)
    ed.resume()


# a drag's handler by the signal type it carries (the seam: maps
# graphmodel.IMAGE / GEOMETRY / MASK to its own)
CREATE = {graphmodel.VALUE: _value_drag, graphmodel.TRIGGER: _value_drag,
          graphmodel.IMAGE: _create_render, graphmodel.GEOMETRY: _create_render,
          graphmodel.MASK: _create_render, graphmodel.FIELD: _create_render,
          # a delay dragged onto a reader's stack pin, or the other way
          graphmodel.STACK: _create_render, graphmodel.CAMERA: _create_render}


def pin_type(view: graphmodel.View, pin: str) -> str:
    """A pin's signal type: its port's in `view`, else by its prefix (a
    render pin carries a picture)."""
    hit = view.owner(pin) if view is not None else None
    if hit is not None and hit[1] is not None:
        return hit[1].type
    return graphmodel.IMAGE if graphmodel.pin_kind(pin) in ("rout", "rin") else graphmodel.VALUE


def _drag_type(view: graphmodel.View, a: str, b: str) -> str:
    """The type a drag is dispatched by: a render type if either end has one."""
    types = [pin_type(view, a), pin_type(view, b)]
    return next((t for t in types if t in graphmodel.RENDER_TYPES), types[0])


def _create(panel, st: dict, view: graphmodel.View) -> None:
    """The widget's create query: a pin dragged onto another pin."""
    if ed.begin_create(COLOURS[graphmodel.VALUE], 2.0):
        got = new_link()
        if got is not None:
            pa, pb = st["names"].get(got[0]), st["names"].get(got[1])
            if pa and pb:                   # a one-output node's out stub
                pa, pb = graphmodel.stub_pin(view, pa), graphmodel.stub_pin(view, pb)
                # (a folded group's pin is its member's)
                pa, pb = graphmodel.real_pin(view, pa), graphmodel.real_pin(view, pb)
            if pa and pb and pa != pb:
                if graphmodel.is_stub(pa) or graphmodel.is_stub(pb):   # a one-output node's stub
                    _stub_drag(panel, st, view, pa, pb)
                else:
                    CREATE.get(_drag_type(view, pa, pb), _create_render)(panel, st, view,
                                                                         pa, pb)
        else:
            wid = new_node()            # … or onto nothing: the add menu
            if wid is not None:
                _sprout_drag(panel, st, view, wid)
        ed.end_create()                 # only after a begin that opened (the widget asserts)


# ---- a drag onto a collapsed node's stub, and landing it ----

BOTH_STUBS = "drag from a port: expand one of the two nodes first"
GROUP_STUB = "{name} is folded: drop it on one of its pins, or open it (+)"
LAND_HINT = "let go: pick one of {label}'s ports"
LAND = "##graph.land"
ONTO = "##graph.onto"                   # a node let go over several cables: which one
SPROUT = "##graph.sprout"               # a cable let go in empty space: the add menu
ADD_SEARCH = "search nodes"             # the picker's search field
LAND_SEARCH = "search ports"
SPROUT_HINT = "let go: add a node here, wired to {name}"
SPROUT_STUB = "drag from a port: expand {name} first"
SPROUT_FROM = "add, wired to {name}"
# How many frames the sprout waits for the node its pick makes. The pick is
# an undo step like any other, so the node is in the view the frame after
# it lands; a pick that was refused makes none, and the wait has to end.
SPROUT_WAIT = 4


def stub_refusal(view: graphmodel.View, a: str, b: str) -> str | None:
    """Why a drag between pins `a` and `b`, one of them a node's stub, can
    open no port picker: both are stubs (once a one-output node's out stub
    stands for its output, `graphmodel.stub_pin`), the stub is a folded
    group's (its picker would be empty: the group's pins are the drop),
    or both are outputs (inputs)."""
    if graphmodel.is_stub(a) and graphmodel.is_stub(b):
        return BOTH_STUBS
    stub, fixed = (a, b) if graphmodel.is_stub(a) else (b, a)
    g = view.group(graphmodel.stub_node(stub))
    if g is not None:           # a folded group has no ports to pick
        return GROUP_STUB.format(name=g.name)
    into = graphmodel.pin_kind(stub) == graphmodel.STUB_IN
    if into == (not graphmodel.is_output(fixed)):
        return graphmodel.SAME_SIDE
    return None


def _stub_drag(panel, st: dict, view: graphmodel.View, a: str, b: str) -> None:
    """A cable dragged onto (or from) a collapsed node's stub: held, it says
    which node's ports it will offer; let go, the picker opens (`st["land"]`,
    drawn by `_menus`) — what it lands on goes through `land`."""
    why = stub_refusal(view, a, b)
    if why is not None:
        _drag_tip(why)
        ed.reject_new_item(imgui.ImVec4(*REFUSED_RGB), 2.0)
        return
    stub, fixed = (a, b) if graphmodel.is_stub(a) else (b, a)
    nid = graphmodel.stub_node(stub)
    n = view.node(nid)
    _drag_tip(LAND_HINT.format(label=n.label if n is not None else nid))
    if ed.accept_new_item(COLOURS[graphmodel.VALUE], 2.0):
        open_land(panel, st, view, fixed, nid)


def open_land(panel, st: dict, view: graphmodel.View, fixed: str, nid: str) -> list:
    """The port picker for a drag from pin `fixed` let go on node `nid`'s
    stub: its choices (`graphview.land_choices`, each with the refusal
    `Edit.connect` would give) held in `st["land"]` until one is picked or
    the menu closes; the next `_menus` opens it. Returns the choices."""
    choices = land_choices(panel, fixed, nid)
    st["land"] = {"fixed": fixed, "node": nid, "choices": choices, "open": True}
    return choices


def land_choices(panel, fixed: str, nid: str) -> list:
    """The pins of node `nid` a drag from pin `fixed` could land on, each
    with why it would be refused (`PanelClient.land_choices`)."""
    client = ui_client.of(panel)
    return client.land_choices(fixed, nid) if client is not None else []


def land(panel, fixed: str, pin: str) -> ui_client.Asked:
    """A port picked from a stub's picker: the cable from `fixed` to `pin`
    (either order) as if it had been dragged there (`connect`: a value
    cable or a picture's wire, one undo step). The picker closes."""
    st = _state(panel)
    st["land"] = None
    return connect(panel, fixed, pin)


def _land_menu(panel, st: dict, view: graphmodel.View, m: ui_menu.Menu) -> None:
    """The stub's picker: the node's ports a drag may land on, by port
    group when there are more than twelve; a refused one is left out (and
    when every one is, the first refusal is said)."""
    held = st["land"]
    n = view.node(held["node"])
    label = n.label if n is not None else held["node"]
    m.heading(f"onto {label}")
    ok = [c for c in held["choices"] if c[3] is None]
    if not ok:
        first = next((c[3] for c in held["choices"] if c[3]), None)
        m.note(graphmodel.NOTHING_TAKES.format(label=label)
               + (f": {first}" if first else ""))
        return
    groups: dict[str, list] = {}
    for c in ok:
        groups.setdefault(c[2] or "", []).append(c)
    nested = len(ok) > 12 and len(groups) > 1
    if nested:
        m.search(LAND_SEARCH)               # a node with many ports: type one
    for g, items in groups.items():
        with (m.sub(f"{g or 'misc'} ({len(items)})") if nested
              else contextlib.nullcontext()):
            for pin, text, _, _ in items:
                m.item(text, lambda pin=pin: land(panel, held["fixed"], pin), id=pin)


# ---- a drag let go in empty canvas: add a node there, wired ----


def sprout_pin(view: graphmodel.View, st: dict, wid: int) -> str:
    """The pin a drag into empty canvas comes from, as a drag reads it: a
    one-output node's out stub is its output pin (`graphmodel.stub_pin`), a
    folded group's boundary pin its member's (`real_pin`). "" where the
    widget id names no pin."""
    pin = st["names"].get(wid, "")
    if not pin:
        return ""
    return graphmodel.real_pin(view, graphmodel.stub_pin(view, pin))


def _sprout_drag(panel, st: dict, view: graphmodel.View, wid: int) -> None:
    """A cable dragged into empty canvas: held, it says that letting go
    adds a node wired to this pin; let go, the add menu opens there
    (`st["sprout"]`, drawn by `_menus`) and what is picked is made and
    wired back to the pin (`_sprout_settle`).

    A pin still a STUB once the drag has read it — a collapsed node with
    more than one output, or an input stub — is refused in words, as a drag
    between two stubs is (`stub_refusal`): which port the cable leaves is
    the person's to say, and a second picker before the add menu is worse
    than expanding the node."""
    pin = sprout_pin(view, st, wid)
    if not pin:
        return
    if graphmodel.is_stub(pin):
        n = view.node(graphmodel.stub_node(pin))
        _drag_tip(SPROUT_STUB.format(name=n.label if n is not None else pin))
        ed.reject_new_item(imgui.ImVec4(*REFUSED_RGB), 2.0)
        return
    _drag_tip(SPROUT_HINT.format(name=_name(view, pin)))
    if ed.accept_new_item(COLOURS[graphmodel.VALUE], 2.0):
        at = imgui.get_mouse_pos()          # canvas units, inside the editor
        st["sprout"] = {"pin": pin, "at": (at.x, at.y), "open": True}


def _sprout_menu(panel, st: dict, view: graphmodel.View, m: ui_menu.Menu) -> None:
    """The add menu a cable let go in empty canvas opens: the picker's own
    rows (`picker`, searched), headed by the pin the cable came from. The
    node lands where the cable was let go."""
    held = st["sprout"]
    m.heading(SPROUT_FROM.format(name=_name(view, held["pin"])))
    picker(panel, view, held["at"], m)


def _still_picking(panel, st: dict) -> bool:
    """Is the row that was picked still being answered? Some rows of the
    picker add nothing themselves: **effects…** opens the tile dialog, and
    a starter whose routes are taken opens the Replace / Keep modal. The
    node arrives when that is answered, which is as long as the person
    takes — so the wait for it does not run down while one is up."""
    if fxpick.state(st) is not None:
        return True
    return ui_routing.route_asked(panel) is not None


def _sprout_settle(panel, st: dict, view: graphmodel.View) -> None:
    """Wire what the sprout menu added back to the pin the cable came from.

    The new node is whatever this frame's view holds and the frame of the
    pick did not (`st["sprout_wire"]`), which is the one answer that holds
    for every row of the picker: each has its own edit and its own words for
    what it added. It takes the one port of it that can have the cable, and
    opens the port picker where several can (`open_land`) — the same picker
    a drag onto a collapsed node's stub opens, so the two gestures end the
    same way. Nothing new after `SPROUT_WAIT` frames: the pick made no node
    (it was refused, or it only selected one), and the wait is dropped.

    A node that can take no cable from that pin — a picture node asked for
    the hands' geometry — stays where it was asked for, and the head says
    why nothing was wired: the alternative is a new node standing there
    unwired with no word about it."""
    held = st.get("sprout_wire")
    if held is None:
        return
    fresh = [n.id for n in view.nodes if n.id not in held["before"]]
    if not fresh:
        if _still_picking(panel, st):
            return                          # the pick has a dialog of its own
        held["left"] -= 1
        if held["left"] <= 0:
            st["sprout_wire"] = None
        return
    st["sprout_wire"] = None
    fixed = held["pin"]
    why = None
    for nid in fresh:
        choices = land_choices(panel, fixed, nid)
        ok = [c for c in choices if c[3] is None]
        if len(ok) == 1:
            land(panel, fixed, ok[0][0])
            return
        if ok:
            open_land(panel, st, view, fixed, nid)
            return
        why = why or next((c[3] for c in choices if c[3]), None)
    n = view.node(fresh[0])
    _note(st, graphmodel.NOTHING_TAKES.format(label=n.label if n is not None else fresh[0])
          + (f": {why}" if why else ""))


def _value_cut(panel, st: dict, view: graphmodel.View, c: graphmodel.VCable) -> None:
    """Delete pressed on a value / trigger cable: the meta controller's rows are
    kept (and say so); anything else goes (`disconnect`)."""
    if c.kind == "setter" and c.ref is not None and c.ref.meta:
        ed.reject_deleted_item()
        _cut_refusal(panel, c).then(lambda why: _note(st, why))
    elif ed.accept_deleted_item():
        disconnect(panel, c)


def _cut_refusal(panel, c: graphmodel.VCable) -> ui_client.Asked:
    """Why cable `c` may not be deleted, asked of the engine ``dry``: comes
    to the engine's words."""
    client = ui_client.of(panel)
    if client is None:
        return ui_client.Asked.now("")
    view = _state(panel).get("view")
    return client.ask(Command("disconnect", c.id), epoch=getattr(view, "epoch", None), dry=True,
                      heard=lambda r: "" if r.ok or r.refusal is None else r.refusal.words)


def _unknown_cut(panel, st: dict, view: graphmodel.View, c: graphmodel.VCable) -> None:
    ed.reject_deleted_item()


def _node_mode_cut(panel, st: dict, view: graphmodel.View, c: graphmodel.VCable) -> None:
    """Delete pressed on a node mode cable: kept, and the head says how to end it."""
    ed.reject_deleted_item()
    _note(st, graphmodel.LEAVE_WORDS)


def _sink_send(panel, c: graphmodel.VCable, verb: str, said: str, **args) -> None:
    """A verb on the sink row behind cable `c`: one step on the meta
    controller's stack, written at once."""
    r = c.ref
    ui_routing.edit(panel, Command(verb, r.target, {"source": r.source, **args}),
                    label=f"{said} {r.source} → {r.target}")


def _sink_cut(panel, st: dict, view: graphmodel.View, c: graphmodel.VCable) -> None:
    """Delete pressed on a cable going out: the value stops being sent."""
    if ed.accept_deleted_item():
        _sink_send(panel, c, "unroute", "stop")


# a delete's handler by the cable's kind
DELETE = {"route": _value_cut, graphmodel.LISTEN: _value_cut, "setter": _value_cut, "sub": _value_cut,
          "input": _value_cut, "render": _delete_render_cable,
          graphmodel.NODE_MODE: _node_mode_cut, graphmodel.SINK: _sink_cut}


def _value_node_cut(panel, st: dict, view: graphmodel.View, n: graphmodel.VNode) -> None:
    """Delete pressed on a modifier or a macro node: it goes, without its
    cables (`accept_deleted_item(False)`): a removed modifier's chain is
    closed over it — what fed it now feeds what it fed — as a removed modifier does."""
    if ed.accept_deleted_item(False):
        remove_node(panel, n.id)


def _fixture_node_cut(panel, st: dict, view: graphmodel.View, n: graphmodel.VNode) -> None:
    """Delete pressed on the meta controller's node (a device, the analyzer, the
    sequencer, a group): an idle one the picker brought on goes off the
    canvas (`take_off`); any other is kept, said."""
    if take_off(st, n) is not None:
        ed.accept_deleted_item(False)
        return
    ed.reject_deleted_item()
    _note(st, NOT_REMOVABLE.format(label=n.label))


NO_REMOVE = graphmodel.NO_REMOVE
NOT_REMOVABLE = graphmodel.NOT_REMOVABLE


def remove_devices(panel, *nids: str) -> ui_client.Asked:
    """Delete on device nodes: an interface (and the analyzers
    listening to it) or an analyzer (`graphview.device_removal`), asked first:
    a ``drop`` of each asks the engine's removal question (drawn by
    `ui_routing.modal`), which names the devices and how many of the loaded
    patch's routes will rest. Remove takes them out of the meta controller
    in one edit, so out of every patch; Cancel changes nothing. A question
    already open takes these as well: one question, one count. It is not an
    undo step: the analyzers are not the patch's. The drops are queued
    together; once every reply is heard it comes to "" (asked), or the first
    refusal; None when no node is such a device; with no client there is no
    question, only a note."""
    st = _state(panel)
    client = ui_client.of(panel)
    if client is None:
        _note(st, NO_REMOVE)
        return ui_client.Asked.now(NO_REMOVE)
    if not any((client.node_menu(nid, act=True) or {}).get("removable") for nid in nids):
        return ui_client.Asked.now(None)
    nodes = list(dict.fromkeys(nids))
    heard: list = []

    def landed(reply) -> str | None:
        heard.append(reply)
        if len(heard) < len(nodes):
            return None
        qid, why = None, None
        for r in heard:
            if r.ok:
                qid = r.results[0].get("question") or qid
            elif r.refusal is not None and r.refusal.code != NO_NODE:
                why = r.refusal.words
                break
        if qid is not None:
            ui_routing.on_answer(panel, qid, lambda choice, got: _removal_said(panel, got.get("said", "")))
        _note(st, why)
        st["said"] = ""
        return "" if why is None else why
    asked = [client.ask(Command("drop", nid), heard=landed) for nid in nodes]
    return asked[-1]

def _removal_said(panel, said: str) -> None:
    """The removal question answered: its words on the status line, and a removed
    device's node (none in the graph now) no longer open or revealed."""
    st = _state(panel)
    view = view_of(panel)
    listed = {n.id for n in view.nodes} if view is not None else set()
    for key in ("open", "revealed"):
        held = st.setdefault(key, set())
        held.difference_update({x for x in held if x.startswith("device:") and x not in listed})
    _note(st, None)
    st["said"] = said


def _device_node_cut(panel, st: dict, view: graphmodel.View, n: graphmodel.VNode) -> None:
    """Delete pressed on a device node: an interface or an analyzer stays on the
    canvas until the sheet is answered (`remove_devices`); any other device is the meta
    controller's, as `_fixture_node_cut` says."""
    client = ui_client.of(panel)
    if client is None or not (client.node_menu(n.id, act=True) or {}).get("removable"):
        _fixture_node_cut(panel, st, view, n)
        return
    ed.reject_deleted_item()
    remove_devices(panel, n.id)


def _voice_node_cut(panel, st: dict, view: graphmodel.View, n: graphmodel.VNode) -> None:
    """Delete pressed on an LFO or an envelope node: it goes
    through its bank, without its cables (a route on its lane stays,
    dormant); a lane envelope is kept, said."""
    why = voice_refusal(panel, n, act=True)
    if why is not None:
        ed.reject_deleted_item()
        _note(st, why)
    elif ed.accept_deleted_item(False):
        remove_node(panel, n.id)


def _lane_cut(panel, st: dict, view: graphmodel.View, c: graphmodel.VCable) -> None:
    """Delete pressed on a sequencer lane's binding: kept — a lane always
    fires an envelope — and the head says how to rebind it."""
    ed.reject_deleted_item()
    _note(st, graphmodel.LANE_NO_DELETE)


DELETE["lane"] = _lane_cut


# a node delete's handler by the node's kind (the seam: maps "render"
# and "output", and a channel too); a kind not listed is the meta controller's
DELETE_NODE = {"modifier": _value_node_cut, "macro": _value_node_cut,
               "lfo": _voice_node_cut, "env": _voice_node_cut,
               "render": _delete_render_node, "output": _delete_render_node,
               "channel": _delete_render_node, "device": _device_node_cut}


def _leave_chip(panel, role: str) -> None:
    """The side pane's leave, for a selected node mode cable or bundle."""
    if ui_client.of(panel) is not None and ui.lit_chip(
            f"{role}: leave node mode##graph.side.leave.{role}", False,
            KIND_COLOURS[graphmodel.NODE_MODE]):
        leave_node_mode(panel, role)


def _node_mode_roles(b: graphmodel.VBundle) -> list[str]:
    """The desks a bundle's node mode cables are from: an expanded one has no delete either."""
    return list(dict.fromkeys(c.ref[0] for c in b.cables
                              if c.kind == graphmodel.NODE_MODE and c.ref is not None))


def delete_bundle(st: dict, b: graphmodel.VBundle) -> str:
    """Delete pressed on a bundle: kept, and the head says how
    to edit its cables ("expand a node to edit its cables"). Returns the words."""
    ed.reject_deleted_item()
    said = graphmodel.LEAVE_WORDS if _node_mode_roles(b) else graphmodel.EXPAND_TO_EDIT
    _note(st, said)
    return said


def _delete_key() -> None:
    """Inside the editor: Delete or ⌫ with the canvas focused queues the
    selection for `_delete` (next frame's query). The editor answers only
    Delete — fn+⌫ on a Mac — and only with the pointer over the canvas."""
    if not (delete_pressed() and imgui.is_window_focused()):
        return
    for nk in ed.get_selected_nodes():
        ed.delete_node(nk)
    for lk in ed.get_selected_links():
        ed.delete_link(lk)


def _delete(panel, st: dict, view: graphmodel.View) -> None:
    """The widget's delete query: the selection's nodes first, by kind
    (`DELETE_NODE`), then its cables, by kind (`DELETE`). The first
    refusal's words stay on the status line for the frame (`st["held"]`, `_note`)."""
    if ed.begin_delete():
        names = st["names"]
        st["dropped"] = {}              # render nodes this delete takes out → what comes of each
        st["held"] = False
        try:
            nk = ed.NodeId()
            while ed.query_deleted_node(nk):
                n = view.node(names.get(nk.id(), "")[2:])
                if n is None:
                    ed.reject_deleted_item()
                    g = group_at(view, names.get(nk.id(), "")[2:])     # a group's members
                    if g is not None:
                        delete_group(panel, g.id)       # its nodes go, the canvas redraws
                    continue
                DELETE_NODE.get(n.kind, _fixture_node_cut)(panel, st, view, n)
                # the editor forgets where a node it deleted sat: one drawn
                # again (kept, brought back on, undone) is placed anew
                st["applied"].pop(n.id, None)
            lk = ed.LinkId()
            while ed.query_deleted_link(lk):
                cid = names.get(lk.id(), "")[2:]
                if cid in st["bundles"]:                # refused in words
                    delete_bundle(st, st["bundles"][cid])
                    continue
                c = next((x for x in view.cables if x.id == cid), None)
                if c is None:
                    ed.reject_deleted_item()
                    continue
                DELETE.get(c.kind, _unknown_cut)(panel, st, view, c)
        finally:
            st.pop("held", None)
        ed.end_delete()


def _popup(panel, key: str, build, at=None, anchor=None) -> str | None:
    """Draw the open menu `key`, described by `build(m)` (`ui_menu`), at
    pointer `at` or under the control whose rect is `anchor` (`draw_kit`).

    The kit's measured panel where the kit is there (`ui_kit.ready`), and
    imgui's own menu items where it is not — as every section that moved
    onto dkit keeps its stock drawing for ``HYPERSPACE_KIT=0``.

    The kit's `menu.popup` is called whether or not the panel is open: its
    closed branch is what resets the open animation and clears
    `menu.LAST_RECT`; a caller that skipped it while closed would leave
    that rect outliving its panel. The ROWS are only built while it is
    open, as the imgui path's `begin_popup` does.
    """
    m = ui_menu.Menu(key)
    if ui_kit.ready():
        if imgui.is_popup_open(key):
            build(m)
        return ui_menu.draw_kit(panel, m, at, anchor)
    if imgui.begin_popup(key):
        build(m)
        rid = ui_menu.draw_imgui(m)
        imgui.end_popup()
        return rid
    return None


def _wire_or_ground(st: dict, asked: tuple[str, str]) -> tuple[str, str]:
    """What a right-click the widget placed on a link or on the background
    (`asked`, the menu's subject) is on: with wires the page strokes, the
    wire the pointer is on (`st["wire_hover"]`) or else the background,
    whatever clear link lies there; otherwise as the widget says."""
    if st["wire_style"] not in OWN_STYLES:
        return asked
    wid = st.get("wire_hover")
    return ("cable", wid) if wid else ("picker", "")


def _menus(panel, st: dict, view: graphmodel.View) -> None:
    """Right-click on the canvas: a pin's menu, a cable's, a node's, the
    picker on the background — and A, which opens that picker at the
    pointer without the click. Opened and drawn with the editor
    suspended."""
    at = imgui.get_mouse_pos()                 # canvas units, inside the editor
    names = st["names"]
    ed.suspend()
    # the editor suspended, the mouse is back in SCREEN pixels — which is
    # what a panel is placed in. `at` above is canvas units, which is what a
    # new node is placed in, and the two are not interchangeable.
    scr = imgui.get_mouse_pos()
    pin, link, node = ed.PinId(), ed.LinkId(), ed.NodeId()
    subject = None
    if ed.show_pin_context_menu(pin):
        subject = ("pin", names.get(pin.id(), ""))
    elif ed.show_link_context_menu(link):
        subject = _wire_or_ground(st, ("cable", names.get(link.id(), "")[2:]))
    elif ed.show_node_context_menu(node):
        subject = ("node", names.get(node.id(), "")[2:])
    elif ed.show_background_context_menu():
        subject = _wire_or_ground(st, ("picker", ""))
    if st.get("over_details"):              # a right-click on the details: theirs, not the canvas's
        subject = None
    if subject is None and add_pressed(panel, st):
        subject = ("picker", "")            # A: the add menu, without the right-click
    if subject is not None:
        st["menu"], st["menu_at"] = subject, (at.x, at.y)
        st["menu_screen"] = (scr.x, scr.y)
        st["menu_sel"] = selected_ids(st)       # what Group would group
        imgui.open_popup(MENU)
    _popup(panel, MENU, lambda m: menu(panel, st, view, m),
           st.get("menu_screen"))
    held = st["land"]                       # a drag let go on a stub
    if held is not None and held.pop("open", False):
        held["screen"] = (scr.x, scr.y)
        imgui.open_popup(LAND)
    if imgui.is_popup_open(LAND):
        # the rows only while the picker is held: a pick drops it
        # (`land`) and the panel can still be open the frame after
        _popup(panel, LAND,
               lambda m: _land_menu(panel, st, view, m) if st["land"] else None,
               (held or {}).get("screen"))
    else:
        # the CLOSED frame is submitted whether or not the picker is still
        # held: `land` drops it the moment a port is picked, and a closed
        # frame is what resets the panel — its open animation, its rect and
        # the query typed into its search field, which would otherwise
        # filter the next drop's ports
        _popup(panel, LAND, lambda m: None, (held or {}).get("screen"))
        st["land"] = None                   # closed without a pick
    held = st["sprout"]                     # a drag let go in empty canvas
    if held is not None:
        if held.pop("open", False):
            held["screen"] = (scr.x, scr.y)
            imgui.open_popup(SPROUT)
        if imgui.is_popup_open(SPROUT):
            # the nodes there are while the menu is still up: what the pick
            # adds is whatever this is missing (`_sprout_settle`)
            held["before"] = frozenset(n.id for n in view.nodes)
            _popup(panel, SPROUT, lambda m: _sprout_menu(panel, st, view, m),
                   held.get("screen"))
        else:
            _popup(panel, SPROUT, lambda m: None, held.get("screen"))
            st["sprout"] = None
            if held.get("before") is not None:      # a row was picked, or Esc
                st["sprout_wire"] = {"pin": held["pin"], "before": held["before"],
                                     "left": SPROUT_WAIT}
    held = st["onto"]                       # a node let go over several cables
    if held is not None:
        if held.pop("open", False):
            held["screen"] = (scr.x, scr.y)
            imgui.open_popup(ONTO)
        if imgui.is_popup_open(ONTO):
            _popup(panel, ONTO, lambda m: _onto_menu(panel, st, view, m),
                   held.get("screen"))
        else:
            _popup(panel, ONTO, lambda m: None, held.get("screen"))
            st["onto"] = None               # closed without a pick
    effect_picker(panel, st, view)          # over the canvas, as a menu is
    patch_picker(panel, st)
    ed.resume()


def menu(panel, st: dict, view: graphmodel.View, m: ui_menu.Menu) -> None:
    """The open right-click menu's rows, for `st["menu"]`."""
    what, name = st["menu"] or ("", "")
    if what == "pin":
        _pin_menu(panel, view, name, m)
    elif what == "cable":
        b = st["bundles"].get(name)
        c = next((x for x in view.cables if x.id == name), None) if b is None else None
        if b is not None:
            _bundle_menu(panel, st, view, b, m)
        elif c is not None:
            _cable_menu(panel, view, c, st["menu_at"], m)
    elif what == "node":
        n = view.node(name)
        g = group_at(view, name) if n is None else None
        if n is not None:
            _group_item(panel, st, m)           # with nodes selected
            _node_menu(panel, view, n, m)
        elif g is not None:
            _group_menu(panel, st, view, g, m)
    elif what == "picker":
        _group_item(panel, st, m)               # with nodes selected
        picker(panel, view, InHand(st["menu_at"]), m)


def port_param(pin: str) -> str | None:
    """The param a ``mod:`` pin is the performer stub of; None for any other pin."""
    kind, _, pid = pin.partition(":")
    return pid if kind == graphmodel.MOD and pid else None


def _pin_menu(panel, view: graphmodel.View, pin: str, m: ui_menu.Menu) -> None:
    """A pin's menu: on a param's `mod` stub, the param menu's Learn items
    — the same function the panel's widgets' menu calls (`Panel._ctx_learn_block`:
    desk, hand ▸ left / right, pad, a role, sink), or Cancel while armed —
    so a learn from here lands as a cable next frame (the view is rebuilt
    from the table); any other pin says what it is."""
    pid = port_param(pin)
    a = panel._view_of(pid) if pid else None
    m.heading(pid or pin)
    if a is None:
        hit = view.owner(pin)
        if hit is not None and hit[1] is not None:
            m.note(f"{hit[0].label} · {hit[1].name}")
        return
    real = panel._real_view(a)
    panel._ctx_learn_block(a.id, real.id if real is not None else a.id, m)


def _cable_menu(panel, view: graphmodel.View, c: graphmodel.VCable, at,
                m: ui_menu.Menu) -> None:
    """A cable's menu: on a listening tag's match pin and stop
    listening, no more; insert ▸ — a modifier of a kind on a route or a
    modifier's input; on a picture cable effects ▸ and every
    other picture node kind (`graphmodel.INSERT_MENU`), made and spliced
    in one undo step, a composite or a switch asked its inlet — the
    starters, delete."""
    m.note(cable_tip(view, c).splitlines()[0])
    if c.kind == graphmodel.NODE_MODE:           # not a row: leaving the node is what ends it
        role = c.ref[0] if c.ref is not None else None
        if role is not None:
            m.item(f"{role}: leave node mode", lambda: leave_node_mode(panel, role))
        return
    if c.kind == graphmodel.SINK and c.ref is not None:
        on = c.ref.enabled
        m.item("hold" if on else "send",
               lambda: _sink_send(panel, c, "enable", "hold" if on else "send", on=not on))
        m.item("stop sending", lambda: _sink_send(panel, c, "unroute", "stop"))
        return
    if c.kind == graphmodel.LISTEN and c.ref is not None:
        pid = c.ref.target
        m.item(ui_routing.PIN_WORDS, lambda: ui_routing.pin(panel, pid))
        m.item(ui_routing.UNLISTEN_WORDS, lambda: ui_routing.unlisten(panel, pid))
        return
    if c.kind in ("route", "input"):
        with m.sub("insert"):
            for kind in MODIFIER_KINDS:
                m.item(kind, lambda kind=kind: insert_modifier(panel, c, kind))
    if c.kind == "render" and c.depth is not None:   # a field into a knob
        with m.sub("depth"):
            for d, words in c.depths:
                m.item(words, (lambda d=d: cable_send(panel, Command("depth", c.id, {"depth": d}),
                                                      f"depth {c.id}")),
                       enabled=d != c.depth)
    if c.kind == "render" and c.type == graphmodel.IMAGE:
        with m.sub("insert"):                   # every picture node
            # the effect picker, spliced into this cable
            m.item(fxpick.MENU_LABEL,
                   lambda: fxpick.open_picker(_state(panel), "insert", at, c.id))
            m.item(patchpick.INSERT_LABEL,
                   lambda: patchpick.open_picker(_state(panel), at, c.id),
                   id="graph.insert.patches")
            for kind, label in graphmodel.INSERT_MENU:
                m.item(label, lambda kind=kind: insert_node(panel, c, kind, None, None, at))
        with m.sub("starters"):                 # laid on this cable's picture
            for which, label in graphmodel.STARTERS:
                if which in graphmodel.CABLE_STARTERS:
                    m.item(label, lambda which=which: add_starter(panel, which, c, at))
    m.item("delete", lambda: _cable_delete(panel, c), variant="destructive")


def _cable_delete(panel, c: graphmodel.VCable) -> None:
    """A cable's menu's **delete**: a render cable is unwired as its own
    undo step (as its own render edit), anything else is disconnected."""
    disconnect(panel, c)


def _bundle_menu(panel, st: dict, view: graphmodel.View, b: graphmodel.VBundle,
                 m: ui_menu.Menu) -> None:
    """A bundle's menu: what it holds, expand its ends (its
    cables appear), and no delete — "expand a node to edit its cables"."""
    m.note(graphmodel.bundle_tip(view, b).split("\n")[0])
    m.note(f"{b.count} cable{'s' if b.count != 1 else ''}")
    m.item("expand both ends", lambda: st["open"].update({b.src, b.dst}))
    roles = _node_mode_roles(b)
    for role in roles:
        m.item(f"{role}: leave node mode", lambda role=role: leave_node_mode(panel, role))
    if not roles:
        m.item(f"delete: {graphmodel.EXPAND_TO_EDIT}", enabled=False)


def learn_params(n: graphmodel.VNode) -> dict[str, list[str]]:
    """The params a node's right-click offers Learn on (so a
    collapsed render node can be learned without expanding): each param
    port's id, by its port group."""
    out: dict[str, list[str]] = {}
    for p in n.ports:
        if p.param is not None and p.direction == graphmodel.IN:
            out.setdefault(p.group or "", []).append(p.param)
    return out


def _node_menu(panel, view: graphmodel.View, n: graphmodel.VNode, m: ui_menu.Menu) -> None:
    m.note(n.label)
    st = _state(panel)
    client = ui_client.of(panel)
    m.item("collapse" if is_open(st, n.id) else "expand",
           lambda: toggle_open(st, n.id))
    learnable = learn_params(n)
    if learnable:
        with m.sub("learn"):                            # the param Learn, per param
            # one port group: its params straight under learn ▸; more than
            # one: a level per group, as the stock menu nested them
            nested = len(learnable) > 1
            for g, pids in learnable.items():
                with (m.sub(f"{g or 'misc'} ({len(pids)})") if nested
                      else contextlib.nullcontext()):
                    for pid in pids:
                        said = client.describe(pid) if client is not None else None
                        label = (said or {}).get("label") or pid
                        with m.sub(label, id=pid):
                            _pin_menu(panel, view, f"{graphmodel.MOD}:{pid}", m)
    menu = client.node_menu(n.id) if client is not None else None
    if n.kind in ("modifier", "macro"):
        m.item("delete", lambda: remove_node(panel, n.id), variant="destructive")
    if n.kind == "device" and (menu or {}).get("removable"):
        m.item("delete", lambda: remove_devices(panel, n.id), variant="destructive",
               tip="Removes it from the meta controller, for every patch")
    if n.kind in graphmodel.BANK_SCHEMES:          # an LFO, an envelope
        why = (menu or {}).get("kept")
        m.item("delete", (lambda: remove_node(panel, n.id)) if why is None else None,
               enabled=why is None, variant="destructive", tip=why or "")
    if n.kind in graphmodel.FRAME_VKINDS:
        render_node_menu(panel, n, m, menu)
    if n.kind == graphmodel.META_GROUP:           # the meta controller's group of a patch
        m.item("update patch", lambda: save_patch(panel, n.id, n.label),
               tip=META_GROUP_UPDATE_TIP)
        m.item("delete group", lambda: delete_group(panel, n.id), variant="destructive",
               tip=META_GROUP_DELETE_TIP)


def picker(panel, view: graphmodel.View, at, m: ui_menu.Menu) -> None:
    """The node picker (right-click on the canvas): a modifier of each
    kind, a macro not on the canvas yet; the node lands at `at` — in hand,
    under the pointer until a click, when `at` is the add menu's (`InHand`);
    where a cable was let go when it is the sprout's.

    It SEARCHES (`ui_menu.Menu.search`): typing filters every row under it
    to one breadcrumbed list, so a node is reached by its name rather than
    by walking the submenu it sits in."""
    m.heading("add")
    m.search(ADD_SEARCH)
    with m.sub("modifier"):
        for kind in MODIFIER_KINDS:
            m.item(kind, lambda kind=kind: add_modifier(panel, kind, at))
    st = _state(panel)
    for scheme in graphmodel.BANK_SCHEMES:       # an LFO, an envelope: one not drawn, or another
        why = add_refusal(panel, scheme)
        one = graphmodel.BANK_WORDS[scheme][0]
        with m.sub(one):
            for n in unused(st, view, scheme):
                m.item(n.label, lambda n=n: bring_on(panel, n, at), id=n.id)
            new = NEW_VOICE.format(what=one)
            m.item(new if why is None else f"{new}: {why}",
                   (lambda scheme=scheme: add_voice(panel, scheme, at)) if why is None else None,
                   enabled=why is None)
    for n in unused(st, view, graphmodel.SEQ):   # the one sequencer, while it is not drawn
        m.item(n.label, lambda n=n: bring_on(panel, n, at), id=n.id)
    render_picker(panel, at, m)                 # an effect, a switch …
    for n in view.nodes:                        # the ground, while no wire names it
        if n.id == graphmodel.GROUND_ID and not drawn_node(st, n):
            m.item(n.label.lower(), lambda n=n: bring_on(panel, n, at), id=n.id)
    _spawn_menu(panel, at, m)                   # a patch, spawned here
    free = macros_free(panel, view)
    if free:
        with m.sub("macro"):
            for mid in free:
                m.item(mid, lambda mid=mid: show_macro(panel, mid, at))
    idle = external(st, view)
    if idle:
        with m.sub(EXTERNAL):
            for n in idle:
                m.item(n.label, lambda n=n: bring_on(panel, n, at), id=n.id)
