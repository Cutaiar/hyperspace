"""The render graph: the frame as nodes, evaluated in dependency order.

`Renderer._draw_frame` (render.py) builds or reuses the graph for this
frame's views, then evaluates it: `build_graph` builds the frame as nodes
from the renderer's `Wiring` (a wired frame, every node of it an ordinary
node a wire reaches; nothing else is built. `EMPTY` is the empty frame, and
an old loadable patch's words are wired only by the one-way migration,
`graphmigrate`) and `Graph.evaluate` runs the nodes once each, in an order
computed when the graph is built, never per frame. Every golden frame is
drawn byte for byte by the wires, proven node for node by `signature`
against the recorded reference (`tests/fixtures/frame-signatures.json`).

Node kinds:

- **Geometry** (`Shape`, `Hands`): draw calls in the scene's camera (the
  camera node wired into its `camera`, `camera.<n>`), no framebuffer of its own. The shape is the see-through
  4D shape; the hands (`ghost.py`'s parts and styles) are solid geometry,
  settled once a frame (`Hands.run`) and drawn by whatever holds them: the
  scene, the hands' layer, or both. There is one node per instance
  (`hands.1`, `hands.2`), solid or as lines. The point cloud (`PointCloud`,
  kind `cloud`, the patch's own node, `CloudAt`) draws the points of the
  cloud device it names, solid, posed as the shape, where a wire puts it
  into a scene. An instancing node (`Instances`, kind `instances`,
  `InstancesAt`) takes the shape or a cloud and is geometry itself: their
  copies, in a scene in that geometry's place.
- **Scene** (`Scene`): any number of geometries into one colour + depth
  target (`render.SceneTarget`): the solid geometry first (the hands,
  depth written), then the sorted see-through shape, depth-tested against
  them and writing its own visible surface after (`render.DEPTH_ALPHA`).
- **Layer** (`HandsLayer`, `Readout`, `Cover`): one geometry into its own
  target. The hands' layer is the hands alone in the shared camera with
  their own colour and depth (`Ghost.layer`); the readout is the guide and
  the tethers' labels, a texture laid on at the outputs, never through an
  effect; the cover is the faces' coverage mask.
- **Composite** (`Composite`): `over` laid on `under` — over, add, or
  depth-aware (hidden where the scene's visible surface is nearer,
  `render.LAYER_DEPTH_BIAS`); `under` lies over the ground at the
  composite's own `under_alpha`. A scene wired into its `over` clears
  see-through, so the picture under shows where the scene draws nothing.

And the kinds that wrap what exists:

- **FX** (`Effect`, `Slot`, `Shown`): each effect instance is an image
  node (`Effect`: one pass of its file's program, `FxChain.run_one`), the
  run a chain of them in wire order ending in an output's end (`Shown`, one
  per picture an output shows); an effect's slot (`acid.1.slot.2`) runs the
  instance again on another picture (a through output's), with the one set
  of knobs. An effect that is off reads its input through: no pass, no
  texture.
- **The look-back** is no node: a delay keeps the pictures (its stack,
  `stack.DelayStack`), the Trail and Read effects read them; the
  migration makes a saved look-back those parts (`graphmigrate.lookbacks`),
  and `read_graph` refuses a `lookback` entry as a kind it does not know.
- **The dream** is an effect file (`shaders/fx/dream.glsl`, its Python
  half `dreamhook.py`); the migration makes a saved one its folded chain
  (`graphmigrate.dreams`), and `read_graph` refuses an old `{"kind":
  "dream"}` entry.
- **Output** (`Output`): one render output — `fit`, flip, the hands over,
  the readout, the dim — exactly `Renderer._compose`, so an output in
  another context gets the same five-step `outputs.Handoff`.
- **Media** (`MediaNode`, `channel.a` … `channel.h`): a media channel
  fitted to the frame, into any picture port a wire names; straight into
  a composite's `under`, the composite's own fit of it, at its
  `under_alpha`.
- **Pattern** (`PatternNode`, `pattern.1`): the face pattern as a picture
  with its media layer's input (`pattern.1.media`). With the shape's `faces`
  port (`shape.1.faces`) these are the two ends a channel's own shaders reach
  the faces by. A branch is made at the size its
  consumer asks (`Node.size_for`, `Frame.at`): the faces' `FACE_PIC`², the
  pattern's layer at its channel's own, the frame's for everything else.
- **Switch** (`SwitchNode`, `switch.1`, `switch.2` …): eight pictures in, the
  one its `select` picks out (`Frame.selects`) — a cut; only the picked
  input's branch is made (`Graph.pulled`).

**Materialised and painted images.** A Scene or Layer node *makes* a
texture that lives until the next frame (`image(frame)`); the History,
Composite and FX nodes *paint* into whatever framebuffer their consumer
hands them (`paint(frame, dst)`) — a composite paints straight into the
chain's half-float input, the chain writes straight into the output's
window. An intermediate texture there would quantise the picture, so the
painted nodes are pulled by their consumer and the picture's end (`Shown`)
decides where the picture lands:
**a picture with one consumer at the frame size, unflipped, paints
straight into that output; otherwise once into a frame texture that each
of its outputs shows** (`Renderer._frame_target`, `_show`). A consumer
that needs a texture of a painted node (the capture of a composite) gets
it materialised once a frame (`Composite.image`).

**What is static and what is per frame.** The node set, the wiring and
the order are a function of the views' count and the renderer's `Wiring`
(`graph_key`, `Graph.wiring`): the renderer keeps the last graph and
builds a new one only when either changes. A window's mutes (picture,
hands) are read by its output each frame, never a rebuild. Each output is
wired to its end, and shows exactly that. An end with no output this frame
is skipped and its nodes read 0 ms.

**The graph in the loadable patch.** A loadable patch carries a `graph`
section, a wired frame: plain JSON listing node instances by kind and
their wires, never a param (`GraphSpec`, `read_graph`; the kinds in
`NODE_KINDS`). What it says becomes the `Wiring` the graph is built
from — every wire, each hands node solid or as lines, how a hands layer
is laid on — and the effect nodes the chain holds (`FxState.hold`). An
effect node is named by the id rule, `<file>.<n>` from 1 (`acid.1`,
`acid.2`, its params `acid.2.*`); a hands node by the same rule,
`hands.<n>` from 1 (each its own `Ghost`, `Renderer.ghost_of`, its own
`hands.<n>.*` params), `hands.2.layer` its layer. No section is the empty frame; one
this build cannot read (an older file's among them: the migration reads
those, `tools/migration/oldsection.py`) is a note and black (loadable.py,
`GraphSection`). The words the OUTPUT and LOOKBACK pages say an old
`Wiring` in are here too (`hands_words`, `graph_words`, read off the
wires).

Render stack (ARCHITECTURE §3): this module reads params through the
objects it is handed and never writes one; it imports moderngl and its
sibling render modules only, never params, routing, library, loadable,
undo or control. Node methods are `run`, `paint`, `draw`, `image`,
`depth` — never `apply`.
"""

from __future__ import annotations

import contextlib
import functools
import math
import re
from dataclasses import dataclass, field, replace
from typing import Any, ClassVar

import moderngl
import numpy as np

from . import crops as _crops
from . import fx as _fx
from .field import SHAPE_EXTENT
from .geometry import EYE_NEAR, eye_matrix, posed_model, turn_matrix
from .outputs import View
from .view import (
    BODYMASK_FEATHER,
    BODYMASK_GROW,
    BODYMASK_QUADS,
    CAMERA_KIND,
    DEFAULT_CAMERA,
    DELAY_BEATS,
    DELAY_EVERY,
    GRAPH_WORDS,
    HANDMASK_FEATHER,
    HANDMASK_GROW,
    HANDS_KIND,
    ID_RULE_KINDS,
    INSTANCES_KIND,
    KEY_RAMPS,
    MATTE_FEATHER,
    MATTE_FROM,
    ONE_COPY,
    PATTERN_KIND,
    RESIZE_ASPECTS,
    RESIZE_FILTERS,
    RESIZE_FITS,
    RESIZE_SIDES,
    SEGMENT_FEATHER,
    SEGMENT_LEARN,
    SEGMENT_MODES,
    SEGMENT_QUALITY,
    SHAPE_KIND,
    BodyMaskState,
    CameraState,
    CloudState,
    CutState,
    DelayState,
    HandMaskState,
    InstancesState,
    KeyState,
    MatteState,
    ResizeState,
    SegmentState,
    effect_owner,  # noqa: F401 — re-exported (graphview, patches)
    key_state_id,
    node_name,
    node_owner,  # noqa: F401 — re-exported (patches, graphview)
    pattern_of,
)
from .world import aligned

# port types: a colour picture at the frame's size, a one-channel mask at
# its maker's size, or draw calls (a geometry, drawn by its scene or layer).
# A mask is a pattern — a pixel passes (1) or it does not (0), a value
# between only an edge a softness or a feather asked for — on its own wire,
# never in a picture's alpha; wired where a picture is taken it reads as one
# (white where it passes: `MaskPicture`), one way only
IMAGE, MASK, GEOMETRY = "image", "mask", "geometry"
# a camera node's own wire: what a scene is seen through (`<scene>.camera`)
CAMERA = "camera"
# a port type no node publishes or reads  # DEBT: value-port-unbuilt
VALUE = "value"
"""A port type beside `IMAGE`, `MASK` and `GEOMETRY`: a scalar or a
small vector of floats a node publishes once a frame. The modulation
graph (`modgraph.py`, whose `RENDER_VALUE` is this name) may read one as a
source, like a fed lane. Two uses are named so the node editor can draw them later without a
schema change:

- the palette's ``palette`` value **out** — its slice (the hue, sat and
  val ends) and the ramp's anchors — for a lights sink to take;
- an image-in ``sample`` port on the palette that would set its params
  from a bitmap (a camera frame of a neighbouring install) — an `IMAGE`
  port whose reading becomes values.

**No node publishes or reads a `VALUE` in this plan**: `Node.__init__`
type-checks a wired port, so the first node to declare one wires like
any other."""
# A field is its own wire: a value, or a pair, at every pixel — float32 at the frame's size, signed, unbounded, never
# premultiplied, its .a 0 for a scalar and 1 for a vector (`_lib.glsl`'s
# `as_scalar` / `as_vector`). Made and taken by effect files that say so
# (`// @makes field`, `// @takes <port> field`: `effect_ports`). Wired where a
# picture is taken it reads as grey (`FieldPicture`), one way only: a picture
# into a field port is refused, the converter is a To field (`tofield`)
FIELD = "field"
FIELD_PORT = "field"     # an effect's third port, the field it reads (`fx.FIELD_PORT`)
# a stack — a delay's past frames, kept (`stack.DelayStack`) — and the port
# an effect reads one on (`fx.STACK_PORT`: Read, Trail). A delay makes it; a
# picture port takes a delay as its newest frame
STACK = "stack"
STACK_PORT = "stack"
PORT_NAMES = ("image", "aux", FIELD_PORT, STACK_PORT)   # an effect's own; a knob's is its key
PORT_TYPES = (IMAGE, MASK, GEOMETRY, VALUE, FIELD, STACK, CAMERA)

# ---------------------------------------------------------------- the wiring

# where the hands geometry is drawn: its own layer, laid on at the outputs
# or before the effects, or inside the scene — then an output
# without the scene still gets the layer, so the same hands can be in the
# scene on the projector and a clean layer on the glass
HANDS_IN = ("layer", "scene")
# how a layer is laid on: premultiplied over, added, over but hidden where
# the scene's visible surface is nearer (depth-aware), or screened,
# `src + dst·(1 − src)` — black adds nothing, nothing passes white. Appended,
# never inserted (a saved composite names its blend)
BLENDS = ("over", "add", "depth", "screen")
# black is clear: the graph section's key naming the picture nodes
# whose dark parts are clear (`GraphSpec.keys`), written only when one is
KEYS_KEY = "keys"
KEY_NOT_A_NODE = "keys: {name!r} is not a node of the frame — dropped"
# what a blend says in words, after the layer it lays (over says nothing)
BLEND_WORDS = {"over": "", "add": "added", "depth": "depth-aware", "screen": "screened"}


def blend_words(blend: str) -> str:
    """`blend`'s words (`BLEND_WORDS`): "" for over or one this build has not."""
    return BLEND_WORDS.get(blend, "")
# what the history captures: the scene, or the scene with the
# hands' layer laid on (with the hands inside the scene, the scene holds
# them already)
HISTORY_OF = ("scene", "scene+hands")
# how a hands node draws its style's parts: solid, or
# as lines — the edges of the same meshes (`Ghost.draw_solid(…, lines)`),
# a node's setting in the loadable patch's graph, not a param
DRAWS = ("solid", "lines")
# the letters a media channel is named by (`channel.a` … `channel.z`):
# `media.channels.CHANNELS`, kept here because this module imports no media
# module (the render stack's rule); `test_the_tables_other_parts_mirror_stay_equal`
# holds the two equal. Which of them a patch has is its graph's
# (`GraphSpec.channel_letters`)
MEDIA_CHANNELS = "abcdefghijklmnopqrstuvwxyz"
# the channels an old file's `media.<c>` names (`NEW_IDS`): its eight
OLD_CHANNELS = "abcdefgh"
# the render nodes are named in the new ids — the SYSTEM lines and
# `Graph.timed` say these: the scene's faces' cover; a hands node is `hands.<n>`
# (`wired_hands_name`), its layer `hands.<n>.layer`, its guide `hands.<n>.guide`, a
# channel `channel.a`. `lookback` is no node: the words of an old `Wiring`'s
# placements say it (`placement_words`)
LOOKBACK = "lookback"
COVER = "scene(cover)"
# the side, in texels, of the picture the faces show while something other
# than the pattern is wired into them (the size `shape.faces` asks of what
# feeds it, `Node.size_for`): square, fixed, a
# constant and not a param — 512 cannot be told from it on a face and 2048
# costs several times as much. render.py takes it from here
FACE_PIC = 1024
# how a picture of its own size (`Node.own_size`: a
# delay's, a resize's, an echo's) is laid into a consumer of another shape
# — `media_tex.COVER` (`media_tex.FITS[0]`), written out because this
# module imports no media module; a test holds the two equal
OWN_FIT = 0


def channel_name(c: str) -> str:
    """Channel `c`'s node, and its name as a wired frame's wire end:
    `channel.a` …"""
    return f"channel.{c}"


@dataclass(frozen=True)
class HandsAt:
    """One hands geometry node of the graph: its instance (`n`: node
    `hands.<n>`, its params `hands.<n>.*`), where an old frame drew it
    (`into`: `HANDS_IN`, the migration's) and how it is drawn (`draw`:
    `DRAWS`). Each node is its own `Ghost` (`Renderer.ghost_of`)."""

    n: int = 1
    into: str = "layer"
    draw: str = "solid"

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"hands instance {self.n!r}: a whole number, 1 or more")
        if self.into not in HANDS_IN:
            raise ValueError(f"hands {self.n} into {self.into!r}: one of {', '.join(HANDS_IN)}")
        if self.draw not in DRAWS:
            raise ValueError(f"hands {self.n} draw {self.draw!r}: one of {', '.join(DRAWS)}")


# DEBT: graph-keeps-old-words
@dataclass(frozen=True)
class Wiring:
    """What the graph is built from. A wired frame (`wired`: every wire in
    `wires`) is what `build_graph` builds; an unwired one — the words before
    the wired frame, below, the defaults the factory look — is an old
    loadable patch's, which only the one-way migration reads and wires
    (`oldsection.OldSpec.wiring`, `graphmigrate.wired_wiring`;
    `build_graph` refuses it): where the hands are drawn, how their layer
    is laid on, what the history captures. The renderer holds one
    (`Renderer.wiring`); a loadable patch's `graph` section sets it
    (`GraphSpec.wiring`).

    `hands`: every hands node (`HandsAt`), by instance, each its own
    `Ghost`. In a wired frame they are the section's entries; in the old
    words hands 1 is there with none given (`nodes`), and one hands node
    makes the layer: the one `into` "layer", else the first. `blend` is
    how that layer is laid on.

    `placed`: the effect instances the loadable patch's graph places after
    or into a node (`EffectAt` with `after` / `into`), in the order the
    section lists them: each sits there and not in the chain's run.

    `wires`: the loadable patch's wires the default graph builds as edges
    (`oldsection.split_wires`: those `placed` would write short are in `placed`) — into
    an output's port, overriding what its switches give it; into the
    history's picture; into an effect wired on; into a composite of
    `composites`. Part of the renderer's graph key (`Renderer._graph_for`
    compares the wiring).

    `backdrop`: the channel an old section laid under the scene, and
    `backdrop_history`, whether the capture takes it with the scene. The
    channel is the section's (`media.<c> → backdrop.image`,
    `oldsection.OldSpec.wiring`); a branch into `backdrop.image` is one of `wires`.

    `run`: the effects wired from `frame` into `fx.image`, in wire order —
    the run into All outputs' picture once wired; `()` is the empty run
    (`frame → fx.image`), and so is None (no effect runs in a wiring no
    loadable patch's graph reached: a test meta controller's, a tool's, the
    app's before its first load; one that wants effects gets its run as a
    load does, `graphmigrate.wiring_for`)."""

    hands: tuple[HandsAt, ...] = ()
    blend: str = "over"
    history: str = "scene"
    placed: tuple[EffectAt, ...] = ()
    wires: tuple[Wire, ...] = ()
    composites: tuple[CompositeAt, ...] = ()
    # the media channel laid under the scene before the history ("" none,
    # else a letter of `MEDIA_CHANNELS`), and whether the history captures
    # it too. The channel is the loadable patch's graph (the wire
    # `media.<c> → backdrop.image`); `backdrop_history` the old words'
    # capture of it (the migration writes it as the capture wire; nothing
    # lays it on per frame)
    backdrop: str = ""
    backdrop_history: bool = False
    run: tuple[str, ...] | None = None
    # a wired frame's (`GraphSpec.wired`): `wires` holds every wire, and any
    # hands node may have a layer
    wired: bool = False
    # a wired frame's effect slots past the first (`SlotAt`: each one's
    # effect and number), by effect and slot
    slots: tuple[SlotAt, ...] = ()
    # in a wired frame, the hands node whose layer `blend` is
    # (its entry's `laid`): how that layer is laid on at an output — any
    # other layer is laid over
    laid_on: int = 1
    # the picture nodes keyed, black is clear (`GraphSpec.keys`):
    # each built wrapped in a `KeyNode` (a channel keyed in its own fit pass)
    keys: tuple[str, ...] = ()
    # a wired frame's point clouds (`CloudAt`: each one's number and
    # the device it names), by instance — what `PointCloud` reads
    clouds: tuple[CloudAt, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.backdrop, str) or (
                self.backdrop and (len(self.backdrop) != 1
                                   or self.backdrop not in MEDIA_CHANNELS)):
            raise ValueError(f"wiring backdrop {self.backdrop!r}: '' or a channel's "
                             "letter, a to z")
        if not isinstance(self.backdrop_history, bool):
            raise ValueError(  # noqa: TRY004 — the Wiring's one error type, as its other checks
                f"wiring backdrop_history {self.backdrop_history!r}: true or false")
        names = [getattr(e, "name", None) for e in self.placed]
        if (any(not isinstance(e, EffectAt) or not e.placed for e in self.placed)
                or len(set(names)) != len(names)):
            raise ValueError(f"wiring placed {self.placed!r}: placed effect instances, "
                             "each once")
        for name, value, allowed in (("blend", self.blend, BLENDS),
                                     ("history", self.history, HISTORY_OF)):
            if value not in allowed:
                raise ValueError(f"wiring {name} {value!r}: one of {', '.join(allowed)}")
        ns = [getattr(h, "n", None) for h in self.hands]
        if any(not isinstance(h, HandsAt) for h in self.hands) or len(set(ns)) != len(ns):
            raise ValueError(f"wiring hands {self.hands!r}: hands nodes, each instance once")
        layers = [h for h in self.nodes() if h.into == "layer"]
        if len(layers) > 1 and not self.wired:
            raise ValueError("wiring: one hands node makes the layer, not "
                             + " and ".join(wired_hands_name(h.n) for h in layers))

    def nodes(self) -> list[HandsAt]:
        """Every hands node, by instance. An unwired one (the old words)
        with none given holds hands 1, drawn as a layer, as every old
        frame did."""
        if not self.hands and not self.wired:
            return [HandsAt(1)]
        return sorted(self.hands, key=lambda h: h.n)

    def layer_node(self) -> HandsAt | None:
        """The hands node whose layer the outputs lay on in the old words:
        the one drawn `into` "layer", else the first (the scene's hands,
        laid on an output without the scene); None with no hands node."""
        nodes = self.nodes()
        return next((h for h in nodes if h.into == "layer"), nodes[0] if nodes else None)

    def in_scene(self) -> list[HandsAt]:
        """The hands nodes drawn inside the scene, in instance order."""
        return [h for h in self.nodes() if h.into == "scene"]


# the empty wired frame — what a renderer draws before a loadable patch
# lands, and a `/7` with no graph section (or an empty one): only the
# outputs, nothing wired, black. There is no other fallback.
EMPTY = Wiring(wired=True)
UNWIRED_WIRING = ("an unwired Wiring is the words before the wired frame: an old "
                  "patch's — wire it by the one-way migration (graphmigrate.wired_wiring)")


# ---------------------------------------------------------------- the loadable patch's graph

class GraphError(ValueError):
    """A loadable patch's `graph` section this build cannot read: the load notes
    it and takes the default graph."""


_INSTANCE = r"(?:[2-9]|[1-9][0-9]+)"
MAX_SLOTS = 8         # the most pictures one effect node draws on (as a switch's eight)
# the graph's words, no effect file's (`view.GRAPH_WORDS`)
RESERVED = GRAPH_WORDS
# an effect node: `<file>.<n>`, numbered from 1 (the id rule)
_PLACE_EFFECT = re.compile(rf"(?!(?:{'|'.join(RESERVED)})(?![a-z0-9_]))"
                           r"[a-z][a-z0-9_]*\.[1-9][0-9]*")


def instance_name(file: str, n: int) -> str:
    """Effect node `n` of file `file`, as the graph and `FxState` know it:
    `acid.1`, `acid.2` (`view.node_name`)."""
    return node_name(file, n)


@dataclass(frozen=True)
class EffectAt:
    """An effect instance the loadable patch's graph names.

    Unplaced: node `<file>.<n>` of a file, its params `<file>.<n>.*`,
    its own clock; an entry declares it (kept on no wire: unreached, faint
    on the canvas), and so does a wire naming it. Where it draws is its
    wires (a run from `frame`, a branch), never its `order`.

    Placed: `after` a node — on that node's output, every consumer
    of its picture reading the effect instead — or `into` one — on that
    node's `image` input alone (`output.<n>`: that output's picture) —
    one of the two, never both. Only an old section or an old `Wiring`
    places one (`tools/migration/oldsection.py` reads and checks the
    placement, and the migration writes it as the wires it stands for); a
    wired frame's entry takes no `after` or `into`."""

    file: str
    n: int
    # DEBT: graph-keeps-old-words
    after: str | None = None
    into: str | None = None
    # how many pictures the instance draws on, each its own slot
    # (`image`/`aux` in, a picture out) with the one set of knobs — slot 1
    # its own name, slot k `acid.1.slot.<k>` (`SlotAt`)
    slots: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.file, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", self.file):
            raise ValueError(f"effect file {self.file!r}: an effect's file name, "
                             "lower_snake_case")
        if self.file in RESERVED:
            raise ValueError(f"effect file {self.file!r}: a name the graph's wires keep "
                             f"({', '.join(RESERVED)})")
        if self.after is not None and self.into is not None:
            raise ValueError(f"{self.file} after {self.after!r} and into {self.into!r} at "
                             "once — one of the two")
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"effect {self.file} instance {self.n!r}: a whole number from 1")
        if (not isinstance(self.slots, int) or isinstance(self.slots, bool)
                or not 1 <= self.slots <= MAX_SLOTS):
            raise ValueError(SLOTS_RANGE.format(name=self.name, slots=self.slots,
                                                most=MAX_SLOTS))
        for key, where in (("after", self.after), ("into", self.into)):
            if where is not None and not isinstance(where, str):
                raise ValueError(f"{self.name} {key} {where!r}: a node's name")

    @property
    def name(self) -> str:
        """The node's id (`palette.1`, `acid.2`): its params' prefix,
        its node's name in the graph."""
        return instance_name(self.file, self.n)

    @property
    def placed(self) -> bool:
        return self.after is not None or self.into is not None

    @property
    def where(self) -> tuple[str, str] | None:
        """("after" | "into", the node's name), or None: where its wires
        put it (no stack holds it)."""
        if self.after is not None:
            return "after", self.after
        if self.into is not None:
            return "into", self.into
        return None

    def unplaced(self) -> EffectAt | None:
        """This instance at the default placement: where its wires put
        it (None for instance 1: a placement refused leaves the file
        where its wires put it — an unwired entry is written, never made here)."""
        if self.n >= 2 or self.slots > 1:
            return EffectAt(self.file, self.n, slots=self.slots)
        return None

    def slot_list(self) -> tuple[SlotAt, ...]:
        """Its slots past the first, in order."""
        return tuple(SlotAt(self.name, k) for k in range(2, self.slots + 1))


def _entry_keys(e: dict, kind: str, allowed: tuple[str, ...]) -> None:
    extra = sorted(set(e) - {"kind", *allowed})
    if extra:
        raise GraphError(f"{kind} node: no key {', '.join(map(repr, extra))} "
                         f"(it takes {', '.join(allowed) or 'nothing'})")


def _instance(e: dict) -> int:
    n = e.get("instance", 1)
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        raise GraphError(f"{e.get('kind')} node: instance {n!r}, a whole number from 1")
    return n


def _hands_entry(e: dict) -> tuple[HandsAt, str | None]:
    # (where the hands are drawn is a wire into `scene.geometry` or a layer's `hands`)
    _entry_keys(e, "hands", ("instance", "draw", "laid"))
    laid = e.get("laid")
    if laid is not None and laid not in BLENDS:
        raise GraphError(f"hands node: laid {laid!r}, one of {', '.join(BLENDS)}")
    return HandsAt(_instance(e), draw=e.get("draw", "solid")), laid


def _effect_entry(e: dict) -> EffectAt:
    """An effect entry: its file, its instance, its slots. Where it sits is
    its wires."""
    _entry_keys(e, "effect", ("instance", "file", "slots"))
    if "file" not in e:
        raise GraphError("effect node: names no file")
    return EffectAt(e["file"], _instance(e), slots=e.get("slots", 1))


# The node kinds a loadable patch's graph may name: kind → the reader of one entry
# (a dict with "kind"). A kind missing here is unknown: the section is
# refused in words (`read_graph`), never a crash. A kind is added with one
# line here and its node class in its own block; an entry of a kind not
# hands / effect rides in `GraphSpec.others` as its reader returned it.
NODE_KINDS: dict[str, Any] = {
    "hands": _hands_entry,
    "effect": _effect_entry,
}


# ---------------------------------------------------------------- wires
#
# The loadable patch's graph is nodes plus a wire list: `{"nodes": [...], "wires":
# [{"from": "hands.2", "to": "output.2.hands"}, {"from": "palette", "to":
# "output.1.image"}]}`. A wire names a node's output (`from`: the node's
# name) and an input port (`to`: `<node>.<port>`). An input no wire names
# reads nothing; an effect is where its wires put it, and one on no wire is
# built nowhere.

WIRE_KEYS = ("from", "to")
# a wire into a knob's field port may say how deep the field goes,
# `value + depth × field`; written only when it is not 1, so every other
# wire is saved as it was
WIRE_DEPTH = "depth"
_LAYER = re.compile(rf"hands(?:\.{_INSTANCE})?")
_GHOST = re.compile(rf"ghost(?:\.{_INSTANCE})?")
# and All outputs, `output.all` (a wired frame's: outside one
# `wire_node_kind` keeps the old table, which has no such output)
_OUTPUT = re.compile(r"output\.(?:[1-9][0-9]*|all)")
_MEDIA = re.compile(rf"media\.[{OLD_CHANNELS}]")     # a channel, a wire's end
_NUMBER = r"[1-9][0-9]*"
_COMPOSITE = re.compile(rf"composite\.{_NUMBER}")
_SWITCH = re.compile(rf"switch\.{_NUMBER}")
_DELAY = re.compile(rf"delay\.{_NUMBER}")
_RESIZE = re.compile(rf"resize\.{_NUMBER}")
_MATTE = re.compile(rf"matte\.{_NUMBER}")
_CUT = re.compile(rf"cut\.{_NUMBER}")
_SEGMENT = re.compile(rf"segment\.{_NUMBER}")
_HANDMASK = re.compile(rf"handmask\.{_NUMBER}")
_BODYMASK = re.compile(rf"bodymask\.{_NUMBER}")
_CLOUD = re.compile(rf"cloud\.{_NUMBER}")
_ID_RULE = re.compile(rf"({'|'.join(ID_RULE_KINDS)})\.({_NUMBER})")


def node_number(name: Any) -> tuple[str, int] | None:
    """`node_name` backwards: `switch.2` → ("switch", 2); None for a name
    that is no id-rule node's."""
    m = _ID_RULE.fullmatch(name) if isinstance(name, str) else None
    return (m.group(1), int(m.group(2))) if m else None


_SCENE = re.compile(rf"scene\.{_INSTANCE}")             # `scene.2` …
# a scene's pins — its faces' cover and its depth
# (`scene.cover`, `scene.2.depth` …)
_SCENE_PIN = re.compile(rf"(scene(?:\.{_INSTANCE})?)\.(cover|depth)")
# a scene's geometry port, the one port several wires go into (`MANY_PORTS`)
_SCENE_GEOMETRY = re.compile(rf"scene(?:\.{_INSTANCE})?\.geometry")
# a segment's pins — its foreground, its background, its matte
# (`segment.<n>.fg`, `segment.2.mask` …)
_SEGMENT_PIN = re.compile(rf"(segment\.{_NUMBER})\.(fg|bg|mask)")
_ECHO = re.compile(r"echo\.[1-9][0-9]*")       # the old table's ring frames (`echo.3`)
SWITCH_PORTS = tuple(f"in{i}" for i in range(1, 9))
# what each kind of wireable node makes, and the ports a wire may go into
# (port → type). The scene's and a layer's geometry ports and the
# history's mask port are typed so a drag can say why it is refused: a
# hands node's place is its `into`, the cover is the history's own
WIRE_MAKES = {"scene": IMAGE, "history": IMAGE, "layer": IMAGE, "effect": IMAGE,
              "composite": IMAGE, "ghost": GEOMETRY, "cover": MASK, "output": None,
              "media": IMAGE,
              # the pipeline's picture before its effects, the
              # face pattern as a picture, a switch's selected input; the
              # pipeline end and the faces make nothing
              "frame": IMAGE, "pattern": IMAGE, "switch": IMAGE,
              "fx": None, "shape": None,
              # last frame's picture, a picture at a size of its
              # own, a look-back frame
              "delay": IMAGE, "resize": IMAGE, "echo": IMAGE}
WIRE_TAKES: dict[str, dict[str, str]] = {
    "output": {"image": IMAGE, "hands": IMAGE, "readout": IMAGE},
    "history": {"image": IMAGE, "cover": MASK},
    "effect": {"image": IMAGE, "aux": IMAGE},      # aux, its second picture
    "composite": {"under": IMAGE, "over": IMAGE},
    "scene": {"geometry": GEOMETRY},
    "layer": {"geometry": GEOMETRY},
    "ghost": {}, "cover": {}, "media": {}, "frame": {},
    # the run's end, the pattern's media layer, the faces, and a switch's
    # eight pictures
    "fx": {"image": IMAGE}, "pattern": {"media": IMAGE}, "shape": {"faces": IMAGE},
    "switch": {p: IMAGE for p in SWITCH_PORTS},
    # what a delay keeps for next frame, what a resize crops; an
    # echo reads the look-back, never a wire
    "delay": {"image": IMAGE}, "resize": {"image": IMAGE}, "echo": {},
}
TYPE_WORDS = {IMAGE: "a picture", GEOMETRY: "geometry", MASK: "a mask", FIELD: "a field",
              STACK: "a stack of past frames", CAMERA: "a camera", None: "nothing"}


def effect_ports(name: str) -> tuple[str, dict[str, str]]:
    """(what effect instance `name` makes, port → type of the ports
    a wire may go into), from its file (`fx.ports_of`: `acid.2` is `acid`'s).
    A file not in this build is a picture effect's."""
    return _fx.ports_of(split_instance(name)[0])
WIRE_FROM_WORDS = ("scene, hands …, history, frame, pattern, an effect, a composite, "
                   "a switch, a delay, a resize, echo.1 … or a channel (media.a …)")
WIRE_TO_WORDS = ("output.1 … (image, hands, readout), history.image, fx.image, "
                 "shape.faces, pattern.media, an effect's image or aux, "
                 "a composite's under / over, a switch's in1 … in8, or a delay's or a "
                 "resize's image")
# a node that takes a picture and puts it outside the graph makes none
NO_SOURCE = ("output", "fx", "shape")
AUX = "aux"     # an effect's second picture port (`Effect.INPUTS`)


def takes_of(node: str, kind: str | None) -> dict[str, str]:
    """Port → type of the ports a wire may go into on wired-frame node `node`
    of `kind`: the kind's (`WIRED_TAKES`), an effect's its file's, and a
    picture effect's slot its effect's too. The one lookup wire
    checks and a saved patch's inlets share (`patches.wire_type`)."""
    takes = WIRED_TAKES.get(kind or "", {})
    if kind == "effect":
        return effect_ports(node)[1]
    if kind == "slot" and effect_ports(effect_of(node))[0] == IMAGE:
        return {**takes, **effect_ports(effect_of(node))[1]}
    return takes


def wire_depths(wiring: Any) -> tuple[tuple[str, str, float], ...]:
    """(from, to, depth) of each wire of `wiring` whose depth is not
    1, sorted — what a wiring holds beyond its wires' identity (`Wire.depth`
    compares equal), so a cache keyed by the wiring keys these too."""
    wires = getattr(wiring, "wires", None) or ()
    return tuple(sorted((w.src, w.dst, w.depth) for w in wires if w.depth != 1.0))


def knob_spec(effect: str):
    """Effect (or slot) `effect`'s file's spec (`fx.spec_of`), or None."""
    return _fx.spec_of(split_instance(effect_of(effect) or effect)[0])


def knob_refusal(effect: str, port: str) -> str | None:
    """Why knob `port` of effect instance `effect` takes no field,
    in words (`fx.knob_refusal`), or None (a knob that takes one, or no knob)."""
    spec = _fx.spec_of(split_instance(effect)[0])
    return _fx.knob_refusal(spec, port) if spec is not None else None


def is_knob_port(node: str, kind: str | None, port: str) -> bool:
    """Whether `port` of wired-frame node `node` is a knob's field
    port — an effect's (or its slot's) knob that takes a field."""
    if kind not in ("effect", "slot"):
        return False
    return port not in PORT_NAMES and takes_of(node, kind).get(port) == FIELD


WIRE_DEPTH_IS_A_KNOBS = ("wire {wire} has a depth, and only a field into a knob takes one "
                         "(value + depth × field)")
KNOB_FIELDS_MOST = "{node} takes a field on {most} of its knobs at most"


def makes_of(node: str, kind: str | None) -> str | None:
    """What wired-frame node `node` of `kind` puts out: the kind's
    (`WIRED_MAKES`), a field maker's a field."""
    if kind == "effect":
        return effect_ports(node)[0]
    return WIRED_MAKES.get(kind or "")


def wire_node_kind(name: Any, wired: bool = False) -> str | None:
    """What kind of node a wire's name is (`WIRE_MAKES`'s keys), or None.
    `wired`: a name of a wired frame (`WIRED_MAKES`' keys), in
    the new ids — `hands.1` is the hands geometry there, `hands.1.layer` its
    layer — where an old id (`ghost`, `history`, `media.a` …) is no node."""
    if not isinstance(name, str):
        return None
    if wired:
        return _wired_kind(name)
    if name == ALL_OUTPUTS:
        return None
    if name in ("scene", "history", "cover"):
        return name
    if name in ("frame", "fx", "pattern", "shape"):
        return name
    for kind, pat in (("layer", _LAYER), ("ghost", _GHOST), ("output", _OUTPUT),
                      ("composite", _COMPOSITE), ("media", _MEDIA), ("switch", _SWITCH),
                      ("delay", _DELAY), ("resize", _RESIZE), ("echo", _ECHO)):
        if pat.fullmatch(name):
            return kind
    if _PLACE_EFFECT.fullmatch(name):
        return "effect"
    return None


def is_aux(w: Wire) -> bool:
    """Whether wire `w` goes into an effect's `aux` port: an
    input beside the picture, never a placement — the effect stays where
    it sits (its run, its placement, its own wires) and reads `w.src` there."""
    return w.port == AUX and wire_node_kind(w.node) == "effect"


def split_instance(name: str) -> tuple[str, int]:
    """`acid.2` → ("acid", 2); `hands` → ("hands", 1)."""
    head, _, n = name.partition(".")
    return head, int(n) if n else 1


def _wire_node(dst: Any) -> str | None:
    """A raw wire entry's `to` → the node it goes into, or None."""
    return dst.rpartition(".")[0] if isinstance(dst, str) else None


@dataclass(frozen=True)
class Wire:
    """One wire of the loadable patch's graph: `src`, a node's name
    (its output), into `dst`, `<node>.<port>` (`output.2.hands`,
    `acid.2.image`). JSON `{"from": src, "to": dst}`."""

    src: str
    dst: str
    # how deep a field into a knob goes (`WIRE_DEPTH`). Not part
    # of what the wire is: two wires between the same ports are one wire
    depth: float = field(default=1.0, compare=False)

    def __post_init__(self) -> None:
        if (not isinstance(self.src, str) or not isinstance(self.dst, str) or not self.src
                or "." not in self.dst):
            raise ValueError(f"wire {self.src!r} → {self.dst!r}: from a node's name into "
                             "'<node>.<port>'")
        if (isinstance(self.depth, bool) or not isinstance(self.depth, (int, float))
                or not math.isfinite(self.depth)):
            raise ValueError(f"wire {self.src!r} → {self.dst!r}: its depth is a number, "
                             f"not {self.depth!r}")

    @classmethod
    def of(cls, e: Any) -> Wire:
        """A saved wire entry (`{"from", "to"}`, and `"depth"` when it has one)
        → its Wire. ValueError, TypeError or KeyError for one that is not."""
        return cls(e["from"], e["to"], e.get(WIRE_DEPTH, 1.0))

    @property
    def node(self) -> str:
        """The node the wire goes into (`output.2`, `acid.2`)."""
        return self.dst.rpartition(".")[0]

    @property
    def port(self) -> str:
        return self.dst.rpartition(".")[2]

    def to_json(self) -> dict:
        if self.depth != 1.0:
            return {"from": self.src, "to": self.dst, WIRE_DEPTH: self.depth}
        return {"from": self.src, "to": self.dst}

    def __str__(self) -> str:
        return f"{self.src} → {self.dst}"


@dataclass(frozen=True)
class CompositeAt:
    """A composite node the loadable patch's graph adds: `under` with
    `over` laid on it at `blend`, its ports and its picture wired by the
    wire list — `composite.1`, `composite.2` … One no wire feeds is built
    nowhere."""

    n: int = 1
    blend: str = "over"

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"composite instance {self.n!r}: a whole number from 1")
        if self.blend not in BLENDS:
            raise ValueError(f"composite blend {self.blend!r}: one of {', '.join(BLENDS)}")

    @property
    def name(self) -> str:
        return node_name("composite", self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "composite"}
        if self.n != 1:
            d["instance"] = self.n
        if self.blend != "over":
            d["blend"] = self.blend
        return d


def _composite_entry(e: dict) -> CompositeAt:
    _entry_keys(e, "composite", ("instance", "blend"))
    return CompositeAt(_instance(e), e.get("blend", "over"))


NODE_KINDS["composite"] = _composite_entry


@dataclass(frozen=True)
class SwitchAt:
    """A switch node the loadable patch's graph adds: eight picture
    inputs `in1` … `in8` and one picture out — the selected input's, by
    the param `switch.<n>.select` (off, 1–8; a value, not the graph) —
    `switch.1`, `switch.2` … One no wire feeds or reads is kept, unreached."""

    n: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"switch instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return node_name("switch", self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "switch"}
        if self.n != 1:
            d["instance"] = self.n
        return d


def _switch_entry(e: dict) -> SwitchAt:
    _entry_keys(e, "switch", ("instance",))
    return SwitchAt(_instance(e))


NODE_KINDS["switch"] = _switch_entry


@dataclass(frozen=True)
class DelayAt:
    """A delay node the loadable patch's graph adds: one picture input
    `image`, and out the picture that came into it last frame (z⁻¹) — so a
    loop drawn through one is legal (`wire_loops`) —
    `delay.1`, `delay.2` … One whose picture reaches nothing is unreached
    and holds no buffer (`reaches`)."""

    n: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"delay instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return node_name("delay", self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "delay"}
        if self.n != 1:
            d["instance"] = self.n
        return d


def _delay_entry(e: dict) -> DelayAt:
    _entry_keys(e, "delay", ("instance",))
    return DelayAt(_instance(e))


NODE_KINDS["delay"] = _delay_entry


@dataclass(frozen=True)
class ResizeAt:
    """A resize node the loadable patch's graph adds: its input
    `image` cropped and made at a size of its own (`resize.<n>.*`, values,
    not the graph) — `resize.1`, `resize.2` …"""

    n: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"resize instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return node_name("resize", self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "resize"}
        if self.n != 1:
            d["instance"] = self.n
        return d


def _resize_entry(e: dict) -> ResizeAt:
    _entry_keys(e, "resize", ("instance",))
    return ResizeAt(_instance(e))


NODE_KINDS["resize"] = _resize_entry


@dataclass(frozen=True)
class MatteAt:
    """A matte node the loadable patch's graph adds: its input
    `image` made a mask — by brightness, coverage or a keyed hue
    (`matte.<n>.*`, values, not the graph) — `matte.1`, `matte.2` …"""

    n: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"matte instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return node_name("matte", self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "matte"}
        if self.n != 1:
            d["instance"] = self.n
        return d


def _matte_entry(e: dict) -> MatteAt:
    _entry_keys(e, "matte", ("instance",))
    return MatteAt(_instance(e))


NODE_KINDS["matte"] = _matte_entry


@dataclass(frozen=True)
class CutAt:
    """A cut node the loadable patch's graph adds: its `image`
    cut by the mask on its `mask` port — where the mask passes the picture,
    elsewhere cut away (`cut.<n>.*`, values, not the graph) — `cut.1`,
    `cut.2` …"""

    n: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"cut instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return node_name("cut", self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "cut"}
        if self.n != 1:
            d["instance"] = self.n
        return d


def _cut_entry(e: dict) -> CutAt:
    _entry_keys(e, "cut", ("instance",))
    return CutAt(_instance(e))


NODE_KINDS["cut"] = _cut_entry


# a point cloud's device word on its entry — a role this Mac's device
# list may hold (`[[devices]]`, a `cloud` or `kinect` kind), or "" for none
CLOUD_DEVICE_KEY = "device"
CLOUD_CROP_KEY = "crop"         # its crop quads (`crops.py`), the patch's


@dataclass(frozen=True)
class CloudAt:
    """A point-cloud node the loadable patch's graph adds: a shape with only
    vertices — the latest points of the cloud
    device it names (`device`, a role, picked by hand on its node: "" none),
    drawn where it is wired (`cloud → scene.geometry`), posed as the shape
    is (`cloud.<n>.*`, values, not the graph) and copied by an instancing
    node wired after it — `cloud.1`,
    `cloud.2` …. `crop`: the patch's crop quads for that device
    (`crops.py`, `"crop": [...]`, written only when there are any), which
    the device applies to its depth while this patch is on air
    (`cloud_crops`, `DeviceRegistry.crop`)."""

    n: int = 1
    device: str = ""
    crop: tuple[_crops.CropQuad, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"cloud instance {self.n!r}: a whole number from 1")
        if not isinstance(self.device, str):
            raise ValueError(f"cloud {self.n}: device {self.device!r}, a device's role")  # noqa: TRY004

    @property
    def name(self) -> str:
        return node_name("cloud", self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "cloud"}
        if self.n != 1:
            d["instance"] = self.n
        if self.device:
            d[CLOUD_DEVICE_KEY] = self.device
        if self.crop:
            d[CLOUD_CROP_KEY] = [_crops.row_of(q) for q in self.crop]
        return d


def _cloud_entry(e: dict) -> CloudAt:
    _entry_keys(e, "cloud", ("instance", CLOUD_DEVICE_KEY, CLOUD_CROP_KEY))
    device = e.get(CLOUD_DEVICE_KEY, "")
    if not isinstance(device, str):
        raise GraphError(f"cloud node: device {device!r}, a device's role")
    try:
        crop = _crops.read(e.get(CLOUD_CROP_KEY))
    except ValueError as why:
        raise GraphError(f"cloud node: {why}") from why
    return CloudAt(_instance(e), device, crop)


def cloud_crops(spec) -> dict[str, tuple[_crops.CropQuad, ...]]:
    """A graph's crop quads by the device they crop: every cloud node's
    `crop`, in node order, under the role its `device` names (two clouds of
    one device: both's quads). `spec` None, or no cloud with a device and a
    crop: {}."""
    out: dict[str, tuple[_crops.CropQuad, ...]] = {}
    for c in getattr(spec, "clouds", ()) or ():
        if c.device and c.crop:
            out[c.device] = (*out.get(c.device, ()), *c.crop)
    return out


NODE_KINDS["cloud"] = _cloud_entry


CHANNEL_KEY = "channel"         # a channel entry's letter


@dataclass(frozen=True)
class ChannelAt:
    """A media channel the patch has, `{"kind": "channel", "channel": "b"}`:
    `channel.b`, its params `channel.b.*`, its bin the media section's
    `"b"`. A wire naming a channel declares it too, so the entry is what
    keeps an unwired one (`GraphSpec.channel_letters`)."""

    letter: str = "a"

    def __post_init__(self) -> None:
        if not isinstance(self.letter, str) or len(self.letter) != 1 \
                or self.letter not in MEDIA_CHANNELS:
            raise ValueError(f"channel {self.letter!r}: one letter, a to z")

    @property
    def n(self) -> int:
        return MEDIA_CHANNELS.index(self.letter) + 1

    @property
    def name(self) -> str:
        return channel_name(self.letter)

    def to_json(self) -> dict:
        return {"kind": "channel", CHANNEL_KEY: self.letter}


def _channel_entry(e: dict) -> ChannelAt:
    _entry_keys(e, "channel", (CHANNEL_KEY,))
    try:
        return ChannelAt(e.get(CHANNEL_KEY, "a"))
    except ValueError as why:
        raise GraphError(f"channel node: {why}") from why


def channel_letter(name: Any) -> str | None:
    """`channel.b` → "b"; None for any name that is no channel."""
    if isinstance(name, str) and _CHANNEL.fullmatch(name):
        return name.rpartition(".")[2]
    return None


def with_channels(spec: GraphSpec, letters: Any) -> GraphSpec:
    """`spec` holding a channel entry for each of `letters` it has no entry
    for (wired, keyed or not at all), in letter order; `spec` itself when it
    has them all."""
    have = {c.letter for c in spec.channels}
    more = tuple(("channel", ChannelAt(c)) for c in sorted(set(letters) - have))
    return replace(spec, others=spec.others + more) if more else spec


NODE_KINDS["channel"] = _channel_entry


@dataclass(frozen=True)
class SegmentAt:
    """A segment node the loadable patch's graph adds: its `image`
    cut into a foreground and a background by a matte — three pins,
    `segment.<n>.fg`, `segment.<n>.bg`, `segment.<n>.mask` — the mode, the model's
    level and the rest values (`segment.<n>.*`), never the entry —
    `segment.1`, `segment.2` …"""

    n: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"segment instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return node_name("segment", self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "segment"}
        if self.n != 1:
            d["instance"] = self.n
        return d


def _segment_entry(e: dict) -> SegmentAt:
    _entry_keys(e, "segment", ("instance",))
    return SegmentAt(_instance(e))


NODE_KINDS["segment"] = _segment_entry


@dataclass(frozen=True)
class HandMaskAt:
    """A hand mask the loadable patch's graph adds: the polygon a hands
    node's thumbs and index fingers make on screen, as a mask — its camera,
    grow, feather and invert values (`handmask.<n>.*`), never the entry —
    `handmask.1`, `handmask.2` …"""

    n: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"handmask instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return node_name("handmask", self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "handmask"}
        if self.n != 1:
            d["instance"] = self.n
        return d


def _handmask_entry(e: dict) -> HandMaskAt:
    _entry_keys(e, "handmask", ("instance",))
    return HandMaskAt(_instance(e))


NODE_KINDS["handmask"] = _handmask_entry


@dataclass(frozen=True)
class BodyMaskAt:
    """A body mask the loadable patch's graph adds: the polygon a cloud
    node's fitted body makes on screen, as a mask — its joints, grow,
    feather and invert values (`bodymask.<n>.*`), never the entry —
    `bodymask.1`, `bodymask.2` …"""

    n: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"bodymask instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return node_name("bodymask", self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "bodymask"}
        if self.n != 1:
            d["instance"] = self.n
        return d


def _bodymask_entry(e: dict) -> BodyMaskAt:
    _entry_keys(e, "bodymask", ("instance",))
    return BodyMaskAt(_instance(e))


NODE_KINDS["bodymask"] = _bodymask_entry


@dataclass(frozen=True)
class CameraAt:
    """A camera node the loadable patch's graph adds: a world object — its
    pose and field of view are its state (`camera.<n>.*`, values, never the
    entry) — that the scene its wire goes into is seen through
    (`camera.<n>` → `<scene>.camera`). `camera.1`, `camera.2` …"""

    n: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"camera instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return node_name(CAMERA_KIND, self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": CAMERA_KIND}
        if self.n != 1:
            d["instance"] = self.n
        return d


def _camera_entry(e: dict) -> CameraAt:
    _entry_keys(e, CAMERA_KIND, ("instance",))
    return CameraAt(_instance(e))


NODE_KINDS[CAMERA_KIND] = _camera_entry


@dataclass(frozen=True)
class InstancesAt:
    """An instancing node the loadable patch's graph adds: the copies of the
    geometry wired into its `geometry` (a shape or a point cloud), itself
    geometry a scene draws — how many and how laid out and moving are its
    values (`instances.<n>.*`), never the entry. `instances.1`,
    `instances.2` …"""

    n: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"instances instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return node_name(INSTANCES_KIND, self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": INSTANCES_KIND}
        if self.n != 1:
            d["instance"] = self.n
        return d


def _instances_entry(e: dict) -> InstancesAt:
    _entry_keys(e, INSTANCES_KIND, ("instance",))
    return InstancesAt(_instance(e))


NODE_KINDS[INSTANCES_KIND] = _instances_entry


# ---------------------------------------------------------------- the wired frame
#
# A section that says `"frame": "wired"` holds the whole frame in its wires
# and entries — the shape to the outputs: `hands.1` the tracked hands as
# geometry, `hands.1.layer` their layer, `hands.1.guide` their guide,
# `channel.a` a media channel. Nothing is built that no wire or entry says.
# It is the one section `read_graph` reads: an older one is the migration's
# (`tools/migration/oldsection.py`).

FRAME_KEY = "frame"           # the section's third key …
WIRED_FRAME = "wired"         # … and its one value
ALL_OUTPUTS = "output.all"    # the bus: what a window shows by the meta controller's cable from it
GROUND = "ground"             # a source with no node: wired into an output's port, nothing
# the picture behind the GRAPH page's nodes: the meta controller's own sink,
# one port. Nothing wired in, it is output 1's picture (`outputs.Preview`)
CANVAS = "canvas"
# the frame's entry kinds (`layer` and `guide` take `instance`): a frame
# node exists when a wire names it or an entry declares it (GRAPH keeps
# an unwired one so, faint)
FRAME_KINDS = ("scene", "shape", "pattern", "layer", "guide")
# the one port several wires go into, drawn in their section order (each
# scene's, `scene.2.geometry` too — `is_many_port`)
MANY_PORTS = frozenset({"scene.geometry"})


def is_many_port(dst: Any) -> bool:
    """Is `dst` a port several wires go into, in their order — a scene's
    geometry (`scene.geometry`, `scene.2.geometry` …)?"""
    return isinstance(dst, str) and bool(_SCENE_GEOMETRY.fullmatch(dst))
# what a picture is for in a wired frame (`reaches`): every port of an
# `output.<n>` or `output.all`, and the canvas's picture
SINK_PORTS = ("output", CANVAS)
# No edge is read that no wire says. A node's second
# outputs are pins, named `<node>.<pin>` as a wire's `from` (as All
# outputs' bus pins are): the scene's faces' coverage mask, which a mask
# port takes, and its depth, which a composite's or an
# output's `depth` takes (the hands laid depth-aware). A pin is its node:
# reaching it reaches the node, a loop through it runs through the node.
# A segment has three — its foreground and background pictures and its
# matte (`segment.1.fg`, `segment.2.fg` …: `_SEGMENT_PIN`); unlike the scene's, each
# goes wherever its type is taken
PINS = {"scene.cover": "scene", "scene.depth": "scene"}
DEPTH_PORT = "depth"
# the pin kinds a segment's pins are (`_wired_kind`): what each makes
SEGMENT_PINS = {"fg": IMAGE, "bg": IMAGE, "mask": MASK}
PIN_WORDS = {"scene.cover": "the scene's faces' coverage mask: it goes into a mask port (a "
                            "cut's mask)",
             "scene.depth": ("the scene's depth: it goes into a composite's or an output's "
                             "depth")}
SEGMENT_IS_ITS_PINS = ("{name} makes its pictures on its pins: {name}.fg (the foreground), "
                       "{name}.bg (the background), {name}.mask (the matte)")
DEPTH_TAKES = ("{dst} takes the scene's depth (scene.depth), for the hands laid "
               "depth-aware")
LAYER_TAKES_HANDS = "{dst} takes a hands node (hands.1, hands.2 …): the hands it draws"
BODYMASK_TAKES_CLOUD = ("{dst} takes a point cloud (cloud.1, cloud.2 …): the body fitted "
                        "to its points")
INSTANCES_TAKES = ("{dst} takes a shape or a point cloud (shape.1, cloud.1 …): the "
                   "geometry it copies")
SCENE_TAKES_CAMERA = ("{dst} takes a camera (camera.1, camera.2 …): what the scene is "
                      "seen through")
HANDMASK_TAKES_HANDS = ("{dst} takes a hands node (hands.1, hands.2 …): the fingertips its "
                        "polygon is made of")
HANDMASK_TAKES_CAMERA = ("{dst} takes a camera (camera.1, camera.2 …): what the fingertips are "
                         "seen through")


# the frame kinds whose instance past the first is declared by its entry: the
# scene (not the shape or the pattern)
NUMBERED_FRAME_KINDS = ("scene",)


def entry_declares(kind: Any, n: Any = 1) -> bool:
    """Is a frame kind's entry of instance `n` what declares its node, wired
    or not? `scene.<n>`'s is; any other frame kind's is only what keeps
    it while it is unwired, a wire naming it declaring it."""
    return kind in NUMBERED_FRAME_KINDS and n != 1


def pin_node(name: Any) -> str | None:
    """The node pin `name` (`scene.cover`, `scene.depth`, `segment.2.fg`) is
    an output of, or None for a name that is no pin."""
    if not isinstance(name, str):
        return None
    got = PINS.get(name)
    if got is None:
        m = _SEGMENT_PIN.fullmatch(name) or _SCENE_PIN.fullmatch(name)
        return m.group(1) if m is not None else None
    return got


def scene_pin(name: Any) -> tuple[str, str] | None:
    """A scene's pin → (the scene, which: cover or depth) — `scene.2.depth` →
    ("scene.2", "depth"), `scene.cover` → ("scene", "cover"); None for any
    other name."""
    m = _SCENE_PIN.fullmatch(name) if isinstance(name, str) else None
    return (m.group(1), m.group(2)) if m is not None else None


def scene_name(n: int) -> str:
    """Scene `n`'s name (from 1): `scene`, `scene.2` …"""
    return "scene" if n == 1 else f"scene.{n}"


def cover_name(scene: str) -> str:
    """Scene `scene`'s cover's render node: `scene(cover)` (`COVER`), `scene.2(cover)` …"""
    return COVER if scene == "scene" else f"{scene}(cover)"


def segment_pin(name: Any) -> tuple[str, str] | None:
    """A segment's pin → (the segment, which: fg, bg or mask) —
    `segment.2.bg` → ("segment.2", "bg"); None for any other name."""
    m = _SEGMENT_PIN.fullmatch(name) if isinstance(name, str) else None
    return (m.group(1), m.group(2)) if m is not None else None


GONE_IN_A_WIRED_FRAME = ("{name} is gone in a wired frame: wire the picture "
                         "straight into an effect, a composite or an output")
FRAME_VALUE = "frame {value!r}: the one value is \"wired\""
GEOMETRY_INTO_SCENE = "{src} makes geometry: it goes into scene.geometry"
SLOT_NOT_DECLARED = ('no {name}: {effect} has {have} slot{s} (say "slots": {k} on its '
                     'effect entry)')
SLOTS_RANGE = "effect {name}: slots {slots!r}, a whole number from 1 to {most}"
MAX_SLOTS = 8
OUTPUT_MAKES_NOTHING = ("{src} is an output: it makes nothing to wire on (output 1's "
                        "picture goes on to the canvas alone, by its own cable)")
CANVAS_MAKES_NOTHING = ("canvas is the picture behind the GRAPH page's nodes: it makes "
                        "nothing to wire on")
GROUND_ONLY_INTO_OUTPUTS = "ground goes only into an output's port: it shows nothing there"
# a section that is no wired frame: an old file's, which the migration reads
UNWIRED_SECTION = ('a section is a wired frame ("frame": "wired"); one without it is '
                   "an older file's, which tools/migrate_library.py lifts")

# ---------------------------------------------------------------- the meta controller's wires
#
# Window ports, `depth` among them, are fed by drawn cables (`bus_wire`,
# `window_ports`); `BusCuts` holds which the show cut. A cloud's wire into a
# scene is an ordinary wire of the patch.

BUS_PORTS = ("image", "hands", "guide", "depth")   # the ports a bus cable feeds, per window


# the canvas's default: with nothing wired into `canvas.image`, output 1's
# picture is what it shows. Drawn as a cable; no wire of any section
CANVAS_FOLLOWS = Wire("output.1", f"{CANVAS}.image")


def bus_wire(n: int, port: str) -> Wire:
    """The meta controller's bus cable from All outputs into window `n`'s `port`."""
    return Wire(f"{ALL_OUTPUTS}.{port}", f"output.{n}.{port}")


def is_bus(w: Wire) -> bool:
    """Whether `w` is a bus cable: All outputs' `<port>` into the same port
    of a window (`output.<n>`)."""
    head, _, n = w.node.partition(".")
    return (head == "output" and n.isdecimal() and int(n) >= 1 and w.port in BUS_PORTS
            and w.src == f"{ALL_OUTPUTS}.{w.port}")


def is_fixture_wire(w: Wire) -> bool:
    """Whether `w` is one of the meta controller's own wires — a bus cable (a
    cloud's wire is the patch's own), the loadable patch's to cut and join, or
    the canvas's default (`CANVAS_FOLLOWS`), which stays — never a wire of a
    section."""
    return is_bus(w) or w == CANVAS_FOLLOWS


@dataclass(frozen=True)
class BusCuts:
    """The meta controller's own drawn wires as a loadable patch holds them
    (`loadable.LoadedPatch.bus`): the defaults the loadable patch has `cut` — every other default
    stands. Immutable: `cutting` and `joining` return the new word, so an
    undo mark holds one by reference. JSON (`to_json`, in the loadable patch's file
    under ``bus``; an old show's under ``rig``, read once):
    ``{"cut": [{"from": …, "to": …}, …]}``, sorted; nothing cut is ``{}``."""

    cut: frozenset[Wire] = frozenset()

    def has(self, w: Wire) -> bool:
        """Whether default `w` stands (is not cut)."""
        return w not in self.cut

    def present(self, defaults) -> tuple[Wire, ...]:
        """The `defaults` that stand, in their order."""
        return tuple(w for w in defaults if w not in self.cut)

    def cutting(self, w: Wire) -> BusCuts:
        return BusCuts(self.cut | {w})

    def joining(self, w: Wire) -> BusCuts:
        return BusCuts(self.cut - {w})

    def to_json(self) -> dict:
        if not self.cut:
            return {}
        return {"cut": [w.to_json() for w in sorted(self.cut, key=lambda w: (w.dst, w.src))]}

    @classmethod
    def read(cls, value: Any) -> BusCuts:
        """A show file's ``rig`` value; what is not a wire is left out (a
        hand-edited file never stops a show from opening)."""
        cut = value.get("cut") if isinstance(value, dict) else None
        got: set[Wire] = set()
        for x in cut if isinstance(cut, list) else ():
            try:
                got.add(Wire(x["from"], x["to"]))
            except (TypeError, KeyError, ValueError):
                continue
        return cls(frozenset(got))


def bus_cuts_of(source: Any) -> BusCuts:
    """The bus wires `source` holds (duck-typed: its `bus_cuts`, as the loaded
    loadable patch `loadable.LoadedPatch` has) — the renderer's `bus_source`; None, or a source
    with none, is the frame as it ships: every default standing."""
    got = getattr(source, "bus_cuts", None)
    return got if isinstance(got, BusCuts) else BusCuts()


def window_ports(wires, n: int, bus_cuts: BusCuts | None = None) -> dict[str, Wire | None]:
    """Window `n`'s four ports (`BUS_PORTS`) → the one wire into each, or
    None: its own wire of `wires` (the loadable patch's), else the bus cable when
    `bus_cuts` has it standing — then the wire into All outputs' same port (the
    bus carries it; None while nothing is wired there). Nothing else reaches
    a window."""
    bus_cuts = bus_cuts if bus_cuts is not None else BusCuts()
    own = {w.port: w for w in wires if w.node == f"output.{n}"}
    alls = {w.port: w for w in wires if w.node == ALL_OUTPUTS}
    return {p: own[p] if p in own else (alls.get(p) if bus_cuts.has(bus_wire(n, p)) else None)
            for p in BUS_PORTS}


# the params' prefix of a node of a kind not under the id rule, by its kind —
# the rest of the node's id after the kind's head (the canvas's
# `output.canvas`); any other node's its own id (`param_prefix`). An id-rule node's, an
# effect's, a hands node's and a channel's params are `<node id>.<key>`
# (`node_owner`)
# DEBT: first-scene-is-named-bare
PARAM_PREFIX = {CANVAS: "output.canvas"}


def wired_hands_name(n: int) -> str:
    """The n-th hands geometry node of a wired frame by the id rule:
    `hands.1`, `hands.2` … (its params `hands.<n>.*`)."""
    return node_name(HANDS_KIND, n)


def wired_layer_name(n: int) -> str:
    """The n-th hands node's layer in a wired frame, and its render node:
    `hands.1.layer`, `hands.2.layer` …"""
    return f"{wired_hands_name(n)}.layer"


def wired_guide_name(n: int) -> str:
    """The n-th hands node's guide in a wired frame, and its render node:
    `hands.1.guide`, `hands.2.guide` …"""
    return f"{wired_hands_name(n)}.guide"


def hands_of(name: str) -> str:
    """The hands node a layer or a guide of a wired frame is of, by its
    name: `hands.2.layer` → `hands.2`, `hands.1.guide` → `hands.1` (what it
    draws is the wire into its `hands` port; an old load has this one
    written there, `graphmigrate.drawn_edges`)."""
    return name.rpartition(".")[0]


def param_prefix(name: str) -> str:
    """A wired frame's node id → its params' prefix: the canvas
    `output.canvas`; any other node's prefix is its own id (an id-rule
    node's `switch.1`, a camera's `camera.2`, an effect's `acid.2`, a hands
    node's `hands.2` — its layer's and its guide's too — a channel's
    `channel.a`)."""
    kind = wire_node_kind(name, wired=True)
    if kind in ("layer", "guide"):
        return hands_of(name)
    head = PARAM_PREFIX.get(kind)
    if head is None:
        return name
    rest = name.partition(".")[2]
    return f"{head}.{rest}" if rest else head


_HANDS_W = re.compile(rf"hands\.{_NUMBER}")
_LAYER_W = re.compile(rf"hands\.{_NUMBER}\.layer")
_GUIDE_W = re.compile(rf"hands\.{_NUMBER}\.guide")
_CHANNEL = re.compile(rf"channel\.[{MEDIA_CHANNELS}]")
# an effect's slot past the first — `acid.1.slot.2`, `acid.2.slot.3`
# (slot 1 is the effect's own name and ports)
# DEBT: effect-first-slot-is-the-effect
SLOT_WORD = "slot"
_SLOT = re.compile(rf"({_PLACE_EFFECT.pattern})\.{SLOT_WORD}\.({_INSTANCE})")


def slot_name(effect: str, k: int) -> str:
    """Slot `k` of effect instance `effect` as a wire names it: the
    effect's own name for slot 1, `acid.1.slot.2` past it."""
    return effect if k == 1 else f"{effect}.{SLOT_WORD}.{k}"


def slot_of(name: Any) -> tuple[str, int] | None:
    """`acid.1.slot.2` → ("acid.1", 2); None for anything that is no slot past
    the first."""
    m = _SLOT.fullmatch(name) if isinstance(name, str) else None
    return (m.group(1), int(m.group(2))) if m else None


def split_slot(name: str) -> tuple[str, int]:
    """An effect's wire name → (its effect node, its slot): `acid.1.slot.2`
    → ("acid.1", 2), `acid.1` → ("acid.1", 1) — slot 1 is the effect itself."""
    got = slot_of(name)
    return got if got is not None else (name, 1)


def effect_of(name: Any) -> Any:
    """The effect instance a wire's name runs: a slot's effect, else the
    name itself."""
    got = slot_of(name)
    return got[0] if got is not None else name


@functools.lru_cache(maxsize=4096)
def _wired_kind(name: str) -> str | None:
    """`wire_node_kind(name, wired=True)`: a wired frame's kinds. `frame`
    and `fx` are named so `wire_error` can say they are gone; the cover
    and a name `RESERVED` for no node (`lookback`, `echo.<k>`, `copy`) are
    no node."""
    if name in ("scene", "frame", "fx", GROUND, CANVAS):
        return name
    if name in PINS or _SEGMENT_PIN.fullmatch(name) or _SCENE_PIN.fullmatch(name):
        # each scene's mask and depth pins; a segment's fg, bg and mask
        return name.rpartition(".")[2]
    if _SLOT.fullmatch(name):
        return "slot"                        # an effect's slot past the first
    got = _ID_RULE.fullmatch(name)
    if got:
        return got.group(1)
    for kind, pat in (("hands", _HANDS_W), ("layer", _LAYER_W), ("guide", _GUIDE_W),
                      ("output", _OUTPUT), ("channel", _CHANNEL), ("scene", _SCENE)):
        if pat.fullmatch(name):
            return kind
    if name != "cover" and _PLACE_EFFECT.fullmatch(name):
        return "effect"
    return None


@dataclass(frozen=True)
class _FrameAt:
    """One of the frame's own nodes declared by an entry: one
    only (`n` is 1), named by its kind, `{"kind": <kind>}`."""

    KIND: ClassVar[str] = ""

    @property
    def n(self) -> int:
        return 1

    @property
    def name(self) -> str:
        return self.KIND

    def to_json(self) -> dict:
        return {"kind": self.KIND}


@dataclass(frozen=True)
class SceneAt(_FrameAt):
    """A scene: a picture of the one world, seen through the camera wired
    into its `camera` (`camera.<n>`; none: the default camera), with its
    target and its pins, drawing what is wired into its `geometry` (the
    world objects it may see). `scene` is declared by a wire
    naming it, as a frame kind; `scene.<n>` by its entry, `{"kind": "scene",
    "instance": n}` (`entry_declares`)."""

    n: int = 1
    KIND: ClassVar[str] = "scene"

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"scene instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return scene_name(self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "scene"}
        if self.n != 1:
            d["instance"] = self.n
        return d


@dataclass(frozen=True)
class _NumberedFrameAt(_FrameAt):
    """A frame node by the id rule, `<kind>.<n>` from 1, any number of them:
    declared by a wire naming it, its entry (`{"kind": <kind>, "instance":
    n}`, no `instance` for 1) what keeps it while it is unwired."""

    n: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"{self.KIND} instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return node_name(self.KIND, self.n)

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": self.KIND}
        if self.n != 1:
            d["instance"] = self.n
        return d


@dataclass(frozen=True)
class ShapeAt(_NumberedFrameAt):
    """A polytope, `shape.<n>`, its faces the pattern or what is wired into
    `faces`; its state its own (`view.ShapeState` under its id)."""

    KIND: ClassVar[str] = SHAPE_KIND


@dataclass(frozen=True)
class PatternAt(_NumberedFrameAt):
    """A faces pattern, `pattern.<n>`, and its media layer's input,
    `pattern.<n>.media`; its state its own (`view.PatternState` under its id)."""

    KIND: ClassVar[str] = PATTERN_KIND


@dataclass(frozen=True)
class _HandsPictureAt:
    """A picture of the n-th hands node: drawn from the hands node wired
    into its `hands` port (none, empty)."""

    n: int = 1
    KIND: ClassVar[str] = ""

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"{self.KIND} instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return f"{wired_hands_name(self.n)}.{self.KIND}"

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": self.KIND}
        if self.n != 1:
            d["instance"] = self.n
        return d


@dataclass(frozen=True)
class LayerAt(_HandsPictureAt):
    """The hands drawn alone (`hands.<n>.layer`), to lay
    over a picture or put through effects."""

    KIND: ClassVar[str] = "layer"


@dataclass(frozen=True)
class GuideAt(_HandsPictureAt):
    """The hands' labels and tethers (`hands.<n>.guide`),
    laid over last and never bent."""

    KIND: ClassVar[str] = "guide"


@dataclass(frozen=True)
class SlotAt:
    """An effect's slot past the first: effect instance `effect` run again on another picture — its own
    `image` and `aux` and its own picture out — with the one set of knobs
    and the one clock. `acid.1.slot.2`, `acid.2.slot.3`. Declared by the
    effect's entry (`"slots": 2`), never an entry of its own."""

    effect: str
    k: int

    def __post_init__(self) -> None:
        if not isinstance(self.k, int) or isinstance(self.k, bool) or self.k < 2:
            raise ValueError(f"slot {self.k!r}: a whole number from 2")

    @property
    def name(self) -> str:
        return slot_name(self.effect, self.k)




def _picture_entry(cls):
    def read(e: dict) -> _FrameAt:
        _entry_keys(e, cls.KIND, ("instance",))
        return cls(_instance(e))
    return read


for _cls in (LayerAt, GuideAt, SceneAt, ShapeAt, PatternAt):
    NODE_KINDS[_cls.KIND] = _picture_entry(_cls)
del _cls

# the node kinds a section declares by an entry, one per instance, before a
# wire may name one (as a composite and a switch), and the frame's kinds —
# but a wire of a wired frame naming one of those declares it. (An effect's
# slots are its entry's `slots`, `_WireCtx.slots`, never an entry of their own)
DECLARED = ("composite", "switch", "delay", "resize", "matte",
            "cut", "segment", "cloud", "handmask", "bodymask", CAMERA_KIND, INSTANCES_KIND,
            *FRAME_KINDS)


@dataclass
class _WireCtx:
    """What a wired frame's wire is checked against: the hands nodes, the
    effect files this build has (None: any well-formed name; any node of
    one may be wired), and the nodes declared of each kind that is
    declared."""

    # the hands nodes declared (their names), None: any (a drag on the canvas)
    ghosts: frozenset[str] | None = None
    effects: set[str] | frozenset[str] | None = None
    composites: frozenset[str] = frozenset()
    switches: frozenset[str] = frozenset()
    # every wire of the section, what a knob's fields are counted over.
    # None: the wires are not known (a drag on the canvas)
    wires: tuple[Wire, ...] | None = None
    # the delays and resizes declared (their names)
    delays: frozenset[str] = frozenset()
    resizes: frozenset[str] = frozenset()
    # the effects' slots past the first (their names, `acid.1.slot.2`), None:
    # any (a drag on the canvas)
    slots: frozenset[str] | None = None
    # the mattes declared (their names)
    mattes: frozenset[str] = frozenset()
    # the cuts declared (their names)
    cuts: frozenset[str] = frozenset()
    # the segments declared (their names)
    segments: frozenset[str] = frozenset()
    # the point clouds declared (their names)
    clouds: frozenset[str] = frozenset()
    # the hand masks declared (their names)
    handmasks: frozenset[str] = frozenset()
    # the body masks declared (their names)
    bodymasks: frozenset[str] = frozenset()
    # the cameras declared (their names)
    cameras: frozenset[str] = frozenset()
    # the instancing nodes declared (their names)
    instancers: frozenset[str] = frozenset()
    # the scenes declared (`scene` by a wire, `scene.<n>` by an entry)
    scenes: frozenset[str] = frozenset({"scene"})

    def declared(self, kind: str) -> frozenset[str]:
        """The names of kind `kind` (one of `DECLARED`) the section declares
        (a frame kind's: none here — a wire of a wired frame declares it)."""
        return {"composite": self.composites, "switch": self.switches, "delay": self.delays,
                "resize": self.resizes, "matte": self.mattes,
                "cut": self.cuts, "segment": self.segments,
                "cloud": self.clouds, "handmask": self.handmasks, "bodymask": self.bodymasks,
                CAMERA_KIND: self.cameras, INSTANCES_KIND: self.instancers,
                "scene": self.scenes}.get(kind, frozenset())


# the words for a wired frame's loop (`loop_words`): which drawn wire it
# runs through, and the delay that makes it legal. (A loop is one over drawn
# wires, `wire_loops`; an old section's loop through the frame it migrates
# to is the migration's, `graphmigrate.wired_section`)
LOOP_FACES = ("that makes a loop through the faces ({path}): the faces are drawn inside "
              "the scene — wire it through a delay for last frame's picture")
# a wired frame's words for any other loop: there is
# no frame to name, so they point at the delay that makes it legal
LOOP_PLAIN = "that makes a loop ({path}): wire it through a delay for last frame's picture"


# a wired frame's ports (the table of the global constraints): what each
# kind makes and takes. The shape and the hands make geometry, which goes
# into the scene alone (several wires, `MANY_PORTS`); a slot is an
# effect's; an output and All outputs take a picture, the hands over it
# and the guide over all; `ground` makes nothing, as a picture
WIRED_MAKES = {"scene": IMAGE, "shape": GEOMETRY, "hands": GEOMETRY, "layer": IMAGE,
               "guide": IMAGE, "channel": IMAGE,
               "slot": IMAGE, "output": None, CANVAS: None, GROUND: IMAGE, "effect": IMAGE,
               "composite": IMAGE, "pattern": IMAGE, "switch": IMAGE, "delay": IMAGE,
               "resize": IMAGE,
               # the scene's pins (`PINS`)
               "cover": MASK, DEPTH_PORT: IMAGE,
               # a matte makes a mask of its picture; a cut, its picture cut by
               # a mask; a segment, nothing of its own — its foreground,
               # background and matte are its pins
               "matte": MASK, "cut": IMAGE, "segment": None, **SEGMENT_PINS,
               # a point cloud is geometry, as the shape (into a scene)
               "cloud": GEOMETRY,
               # the hand mask: the polygon its hands' fingertips make, a mask
               "handmask": MASK,
               # the body mask: the polygon its cloud's fitted body makes, a mask
               "bodymask": MASK,
               # a camera: what the scene its wire goes into is seen through
               CAMERA_KIND: CAMERA,
               # an instancing node: the copies of its geometry, geometry
               INSTANCES_KIND: GEOMETRY}
# every edge a port — a layer's and a guide's hands, a composite's and an
# output's depth
WIRED_TAKES: dict[str, dict[str, str]] = {
    "scene": {"geometry": GEOMETRY, "camera": CAMERA}, "shape": {"faces": IMAGE},
    "hands": {}, "layer": {"hands": GEOMETRY}, "guide": {"hands": GEOMETRY}, "channel": {},
    GROUND: {}, "cover": {}, DEPTH_PORT: {},
    "slot": {"image": IMAGE, "aux": IMAGE},
    "output": {"image": IMAGE, "hands": IMAGE, "guide": IMAGE, DEPTH_PORT: IMAGE},
    CANVAS: {"image": IMAGE},
    "composite": {**WIRE_TAKES["composite"], DEPTH_PORT: IMAGE},
    **{k: WIRE_TAKES[k] for k in ("effect", "pattern", "switch", "delay", "resize")},
    "matte": {"image": IMAGE},
    # a cut takes the picture it cuts and the mask it cuts by
    "cut": {"image": IMAGE, "mask": MASK},
    # a segment takes the picture it cuts (its pins take nothing)
    "segment": {"image": IMAGE}, **{k: {} for k in SEGMENT_PINS},
    "cloud": {},
    # the hand mask takes a hands node (its fingertips), as a hands layer does
    "handmask": {"hands": GEOMETRY, "camera": CAMERA},
    # the body mask takes a point cloud (the body fitted to it)
    "bodymask": {"cloud": GEOMETRY},
    CAMERA_KIND: {},
    # an instancing node takes the geometry it copies (a shape or a cloud)
    INSTANCES_KIND: {"geometry": GEOMETRY},
}
WIRED_TO_WORDS = ("output.1 …, output.all (image, hands, guide, depth), canvas.image, "
                  "scene.geometry, scene.camera, "
                  "shape.1.faces, hands.1.layer.hands …, "
                  "hands.1.guide.hands …, "
                  "pattern.1.media, an effect's or its slot's image or aux, a composite's under "
                  "/ over / depth, a switch's in1 … in8, a delay's, a resize's, a "
                  "matte's or a segment's image, a cut's image / mask, a hand mask's hands, a body "
                  "mask's cloud or an instancing node's geometry")
WIRED_FROM_WORDS = ("scene, scene.cover, scene.depth, shape.1, hands.1 …, hands.1.layer …, "
                    "hands.1.guide …, pattern.1, "
                    "an effect, an effect's slot (acid.1.slot.2 …), a composite, a switch, "
                    "a delay, a resize, a matte, a cut, segment.1.fg / .bg / .mask, a hand mask, "
                    "a body mask, a camera (camera.1 …), an instancing node (instances.1 …), "
                    "a channel (channel.a …) or ground")
# a picture into a mask port is refused with the converter's name; a mask
# is promoted to a picture where one is taken, never the reverse
PICTURE_INTO_MASK = "{src} makes a picture, {dst} takes a mask — put a matte between"
PICTURE_INTO_FIELD = "{src} makes a picture, {dst} takes a field — put a To field (tofield) between"
# a stack is a delay's — its past frames, kept at its Depth
STACK_IS_A_DELAYS = ("{dst} takes a stack of past frames, which a delay keeps — wire a delay "
                     "into it (its Depth the frames it keeps)")
# the words for what the split took away
def wire_error(w: Wire, ctx: _WireCtx | None = None) -> str | None:
    """Why wire `w` of a wired frame cannot be, in words — None when it
    can: `frame` and `fx` are gone, a name that is no node, a port that
    does not exist, a port of another type (geometry goes into the scene
    alone, `ground` into an output's port alone, an output's guide takes a
    hands layer or guide), a node the section does not declare, a loop
    into itself. The canvas's drag says the same words."""
    ctx = ctx if ctx is not None else _WireCtx()
    ends = (w.src, w.node)
    for name in ends:
        if name in ("frame", "fx"):
            return GONE_IN_A_WIRED_FRAME.format(name=name)
    src_kind = wire_node_kind(w.src, wired=True)
    if src_kind is None:
        return f"no node {w.src!r}: a wire leaves {WIRED_FROM_WORDS}"
    if src_kind == "output":
        return OUTPUT_MAKES_NOTHING.format(src=w.src)
    if src_kind == CANVAS:
        return CANVAS_MAKES_NOTHING
    if src_kind == "segment":
        return SEGMENT_IS_ITS_PINS.format(name=w.src)
    node, port = w.node, w.port
    kind = wire_node_kind(node, wired=True)
    if kind is None:
        return f"no input {w.dst!r}: a wire goes into {WIRED_TO_WORDS}"
    takes = takes_of(node, kind)                # an effect's (and a slot's) its file's
    if kind in ("effect", "slot") and port not in takes:
        why = knob_refusal(effect_of(node) or node, port)   # a knob, in words
        if why is not None:
            return why
    if port not in takes:
        names = list(takes) if len(takes) < 4 else [next(iter(takes)), "…", [*takes][-1]]
        said = f"it takes {', '.join(names)}" if takes else "nothing is wired into it"
        return f"{node} has no port {port!r} ({said})"
    if src_kind == GROUND and kind != "output":
        return GROUND_ONLY_INTO_OUTPUTS
    makes, want = makes_of(w.src, src_kind), takes[port]
    if w.depth != 1.0 and not is_knob_port(node, kind, port):
        return WIRE_DEPTH_IS_A_KNOBS.format(wire=w)
    if is_knob_port(node, kind, port) and ctx.wires is not None:
        knobs = sorted({x.port for x in ctx.wires
                        if x.node == node and is_knob_port(node, kind, x.port)})
        if port in knobs and knobs.index(port) >= _fx.KNOB_UNITS:
            return KNOB_FIELDS_MOST.format(node=node, most=_fx.KNOB_UNITS)
    # a pin goes where its kind is taken, a depth port takes the scene's
    # depth alone, a layer's or a guide's hands a hands node (the cover goes
    # into any mask port — a cut's mask, a mask's)
    pin = scene_pin(w.src)
    if pin is not None and not (src_kind == "cover" and want == MASK) and not (
            src_kind == DEPTH_PORT and port == DEPTH_PORT):
        words = PIN_WORDS[f"scene.{pin[1]}"]
        if pin[0] != "scene":          # (another scene's pin)
            words = words.replace("the scene's", f"{pin[0]}'s", 1)
        return f"{w.src} is {words}"
    if (port == DEPTH_PORT and kind in ("composite", "output")
            and src_kind not in (DEPTH_PORT, GROUND)):
        return DEPTH_TAKES.format(dst=w.dst)
    if kind in ("layer", "guide") and port == "hands" and src_kind != "hands":
        return LAYER_TAKES_HANDS.format(dst=w.dst)
    if kind == "handmask" and port == "hands" and src_kind != "hands":
        return HANDMASK_TAKES_HANDS.format(dst=w.dst)
    if kind == "bodymask" and port == "cloud" and src_kind != "cloud":
        return BODYMASK_TAKES_CLOUD.format(dst=w.dst)
    if kind == INSTANCES_KIND and port == "geometry" and src_kind not in (SHAPE_KIND, "cloud"):
        return INSTANCES_TAKES.format(dst=w.dst)
    if want == CAMERA and makes != CAMERA:
        return (HANDMASK_TAKES_CAMERA if kind == "handmask" else SCENE_TAKES_CAMERA).format(
            dst=w.dst)
    if makes == GEOMETRY and want != GEOMETRY and kind != "output":
        return GEOMETRY_INTO_SCENE.format(src=w.src)
    if makes == IMAGE and want == MASK:
        return PICTURE_INTO_MASK.format(src=w.src, dst=w.dst)
    if makes == IMAGE and want == FIELD:
        return PICTURE_INTO_FIELD.format(src=w.src, dst=w.dst)
    # a stack port takes a delay, and nothing else
    if want == STACK and src_kind != "delay":
        return STACK_IS_A_DELAYS.format(dst=w.dst)
    # a mask goes where a picture is taken — it reads as one; so does a
    # field, as grey
    if makes != want and not (makes in (MASK, FIELD) and want == IMAGE) and want != STACK:
        return f"{w.src} makes {TYPE_WORDS[makes]}, {w.dst} takes {TYPE_WORDS[want]}"
    for name, k in ((w.src, src_kind), (node, kind)):
        if k == "slot":
            # a slot is its effect's, declared by the effect's entry
            effect, n = split_slot(name)
            if ctx.effects is not None and split_instance(effect)[0] not in ctx.effects:
                return f"no {split_instance(effect)[0]} effect in this build"
            if ctx.slots is not None and name not in ctx.slots:
                have = 1 + sum(1 for x in ctx.slots if effect_of(x) == effect)
                return SLOT_NOT_DECLARED.format(name=name, effect=effect, have=have,
                                                s="" if have == 1 else "s", k=n)
        if k == "effect" and ctx.effects is not None \
                and split_instance(name)[0] not in ctx.effects:
            return f"no {split_instance(name)[0]} effect in this build"
        if k in ("hands", "layer", "guide"):
            hands = name if k == "hands" else hands_of(name)
            if ctx.ghosts is not None and hands not in ctx.ghosts:
                n = split_instance(hands)[1]
                return (f"no {hands} node in this graph (add one: "
                        f'{{"kind": "hands", "instance": {n}}})')
        if k in SEGMENT_PINS and segment_pin(name) is not None:
            # a segment's pin is its segment's: that one declared
            name, k = segment_pin(name)[0], "segment"
        spin = scene_pin(name) if k in ("cover", DEPTH_PORT) else None
        if spin is not None:
            # a scene's pin is its scene's: that one declared
            name, k = spin[0], "scene"
        if k in NUMBERED_FRAME_KINDS and name not in ctx.declared(k):
            n = split_instance(name)[1]
            return (f"no {name} node in this graph (add one: "
                    f'{{"kind": "{k}", "instance": {n}}})')
        if k in DECLARED and k not in FRAME_KINDS and name not in ctx.declared(k):
            return f'no {name} node in this graph (add one: {{"kind": "{k}"}})'
    if w.src == node:
        return f"{node} into itself makes a loop"
    if kind == "output" and port == "guide" and src_kind not in ("layer", "guide", GROUND):
        return f"{w.dst} takes a hands layer or a hands guide (hands.1.layer, hands.1.guide …)"
    return None


def _later(w: Wire) -> bool:
    """Whether wire `w` is read only after this frame (no dependency, never
    on a loop): one into a delay, whose picture is last frame's."""
    return wire_node_kind(w.node, wired=True) == "delay"


def wire_loops(wires: list[Wire]) -> dict[Wire, str]:
    """The wires of a wired frame on a loop — a node reading, through
    wires, its own picture — each with the loop in words (`acid.2 →
    palette → acid.2`). A wire makes its node depend on its source — but a
    wire into a delay: a delay's picture is last frame's, so it depends on
    nothing this frame, and such a wire is never on a loop. Over drawn
    wires only — a pin (`scene.cover`) is its node, so a loop through it
    runs through the scene."""
    deps: dict[str, set[str]] = {}
    for w in wires:
        _depend(deps, w)
    out: dict[Wire, str] = {}
    for w in wires:
        if _later(w):
            continue
        path = _loop_path(deps, w)
        if path is not None:
            out[w] = " → ".join(path)
    return out


def _depend(deps: dict[str, set[str]], w: Wire) -> None:
    """Wire `w`'s dependency (`wire_loops`) into `deps`: its node reads its
    source, a pin its node — none for a wire read after the frame."""
    if not _later(w):
        deps.setdefault(w.node, set()).add(w.src)
        if pin_node(w.src) is not None:
            deps.setdefault(w.src, set()).add(pin_node(w.src))


def _loop_path(deps: dict[str, set[str]], w: Wire) -> list[str] | None:
    """The loop wire `w` closes over `deps` (node → what it reads), as the
    names from `w.node` back to it, each read by the next (`[shape.1, scene,
    shape.1]`), or None when `w.node` is not reached from `w.src`."""
    parent: dict[str, str | None] = {w.src: None}
    todo = [w.src]
    while todo and w.node not in parent:
        cur = todo.pop()
        for d in sorted(deps.get(cur, ())):
            if d not in parent:
                parent[d] = cur
                todo.append(d)
    if w.node not in parent:
        return None
    path: list[str] = []
    cur: str | None = w.node             # w.node … back to w.src, each read by the next
    while cur is not None:
        path.append(cur)
        cur = parent[cur]
    return [*path, w.node]


def _hops(path: list[str]) -> set[tuple[str, str]]:
    """A loop's (reader, read) edges, its names each read by the next."""
    return {(path[i + 1], path[i]) for i in range(len(path) - 1)}


def loop_words(path: str, hops: set[tuple[str, str]]) -> str:
    """The refusal for a wired frame's loop `path` (`shape → scene →
    shape`) whose (reader, read) edges are `hops`: through the
    faces when it runs through a wire into `scene.geometry` (the scene's
    one port), else plain (`LOOP_PLAIN`)."""
    if any(_kind(r) == "scene" for r, _ in hops):
        return LOOP_FACES.format(path=path)
    return LOOP_PLAIN.format(path=path)


def _read_wires(raw: Any, ctx: _WireCtx) -> tuple[tuple[Wire, ...], list[str]]:
    """The section's `wires` → (the wires that stand, the notes for the
    ones refused, each `wire <from> → <to> — why`). Anything that is not
    a list of `{"from", "to"}` strings is unreadable (`GraphError`)."""
    if not isinstance(raw, list):
        raise GraphError("wires is not a list")
    wires: list[Wire] = []
    for e in raw:
        if (not isinstance(e, dict) or not set(WIRE_KEYS) <= set(e)
                or not set(e) <= {*WIRE_KEYS, WIRE_DEPTH}
                or not all(isinstance(e[k], str) for k in WIRE_KEYS)):
            raise GraphError(f'a wire is {{"from": a node, "to": "node.port"}}, not {e!r}'[:140])
        try:
            w = Wire.of(e)
        except ValueError as err:
            raise GraphError(str(err)) from err
        if w in wires:
            raise GraphError(f"the wire {w} twice")
        wires.append(w)
    notes: list[str] = []
    ok: list[Wire] = []
    ctx.wires = tuple(wires)          # what a knob's fields are counted over
    for w in wires:
        why = wire_error(w, ctx)
        if why is not None:
            notes.append(f"wire {w} — {why}")
        else:
            ok.append(w)
    # two wires into one port: each refused, the port reads nothing — but
    # the scene's geometry takes several, drawn in section order
    into: dict[str, list[Wire]] = {}
    for w in ok:
        into.setdefault(w.dst, []).append(w)
    for dst, ws in into.items():
        if len(ws) > 1 and not is_many_port(dst):
            srcs = " and ".join(x.src for x in ws)
            for w in ws:
                ok.remove(w)
                notes.append(f"wire {w} — {dst} takes one wire, and {len(ws)} go into "
                             f"it ({srcs}): it keeps its default")
    loops = wire_loops(ok)
    for w in list(ok):
        if w in loops:
            ok.remove(w)
            notes.append(f"wire {w} — {loop_words(loops[w], _hops(loops[w].split(' → ')))}")
    return tuple(w for w in wires if w in ok), notes


@dataclass(frozen=True)
class GraphSpec:
    """A loadable patch's `graph` section, read (`read_graph`): a wired
    frame's node instances and their wires, in data — never anything that
    is already a param (an effect's on and mix, `hands.1.alpha` are in
    `values`). What the renderer's graph is built from (`wiring`), and the
    effect instances the chain holds (`effect_counts`). A kind not listed
    here rides in `others`.

    The JSON (`to_json`, plain and git-diffable)::

        "graph": {"frame": "wired",
                  "nodes": [{"kind": "hands", "laid": "over"},
                            {"kind": "hands", "instance": 2, "draw": "lines"},
                            {"kind": "effect", "file": "acid", "instance": 2}],
                  "wires": [{"from": "shape.1", "to": "scene.geometry"},
                            {"from": "scene", "to": "acid.2.image"},
                            {"from": "acid.2", "to": "output.all.image"}]}

    `laid` (how a hands layer is laid on at an output: over, add, depth)
    sits on the one hands entry whose layer it is (`laid_on`). `notes`: the
    wires and keys read but refused, each in words — the patch strip says
    them; the rest of the graph stands."""

    hands: tuple[HandsAt, ...] = ()
    laid: str = "over"
    effects: tuple[EffectAt, ...] = ()
    others: tuple[tuple[str, Any], ...] = ()      # (kind, what its reader returned)
    notes: tuple[str, ...] = field(default=(), compare=False)
    wires: tuple[Wire, ...] = ()                  # the wire list, as read
    # whether the section is a wired frame — every one `read_graph` reads is
    # (the migration's reader of an older one says False, `oldsection.OldSpec`)
    wired: bool = True
    # the hands entry `laid` sits on: any hands node may have a layer
    laid_on: int = 1
    # the picture nodes keyed, black is clear (`"keys"`), sorted
    keys: tuple[str, ...] = ()

    @property
    def frame_nodes(self) -> tuple:
        """The frame kinds' entries (`SceneAt`, `LayerAt` …,
        `FRAME_KINDS`), as read, in section order."""
        return tuple(got for k, got in self.others if k in FRAME_KINDS)

    @property
    def slots(self) -> tuple[SlotAt, ...]:
        """Every effect's slots past the first, by effect and slot."""
        return tuple(s for e in sorted(self.effects, key=lambda e: (e.file, e.n))
                     for s in e.slot_list())

    def wiring(self) -> Wiring:
        """The wired `Wiring` this section says: its wires as they stand."""
        if not self.wired:
            raise ValueError(UNWIRED_WIRING)
        return Wiring(hands=self.hands, blend=self.laid, wires=self.wires,
                      composites=self.composites(), wired=True, slots=self.slots, laid_on=self.laid_on, keys=self.keys,
                      clouds=self.clouds)

    def composites(self) -> tuple[CompositeAt, ...]:
        """The composite nodes the section adds, by instance."""
        return tuple(sorted((got for kind, got in self.others if kind == "composite"),
                            key=lambda c: c.n))

    @property
    def switches(self) -> tuple[SwitchAt, ...]:
        """The switch nodes the section adds by instance."""
        return tuple(sorted((got for kind, got in self.others if kind == "switch"),
                            key=lambda s: s.n))

    def _of(self, kind: str) -> tuple:
        return tuple(sorted((got for k, got in self.others if k == kind), key=lambda o: o.n))

    @property
    def delays(self) -> tuple[DelayAt, ...]:
        """The delay nodes the section adds, by instance."""
        return self._of("delay")

    @property
    def resizes(self) -> tuple[ResizeAt, ...]:
        """The resize nodes the section adds, by instance."""
        return self._of("resize")

    @property
    def mattes(self) -> tuple[MatteAt, ...]:
        """The matte nodes the section adds, by instance."""
        return self._of("matte")

    @property
    def cuts(self) -> tuple[CutAt, ...]:
        """The cut nodes the section adds, by instance."""
        return self._of("cut")

    @property
    def segments(self) -> tuple[SegmentAt, ...]:
        """The segment nodes the section adds, by instance."""
        return self._of("segment")

    @property
    def clouds(self) -> tuple[CloudAt, ...]:
        """The point-cloud nodes the section adds, by instance."""
        return self._of("cloud")

    @property
    def cameras(self) -> tuple[CameraAt, ...]:
        """The camera nodes the section adds, by instance."""
        return self._of(CAMERA_KIND)

    @property
    def instancers(self) -> tuple[InstancesAt, ...]:
        """The instancing nodes the section adds, by instance."""
        return self._of(INSTANCES_KIND)

    @property
    def handmasks(self) -> tuple[HandMaskAt, ...]:
        """The hand masks the section adds, by instance."""
        return self._of("handmask")

    @property
    def bodymasks(self) -> tuple[BodyMaskAt, ...]:
        """The body masks the section adds, by instance."""
        return self._of("bodymask")

    @property
    def scenes(self) -> tuple[SceneAt, ...]:
        """The scenes the section declares by an entry (`scene` may be,
        `scene.<n>` must be), by instance."""
        return self._of("scene")

    @property
    def channels(self) -> tuple[ChannelAt, ...]:
        """The media channels the section keeps by an entry, by letter."""
        return self._of("channel")

    def channel_letters(self) -> tuple[str, ...]:
        """The media channels the patch has, by letter: each one an entry
        keeps, a wire comes out of, or the section keys."""
        out = {c.letter for c in self.channels}
        out |= {c for w in self.wires for c in (channel_letter(w.src),) if c}
        out |= {c for k in self.keys for c in (channel_letter(k),) if c}
        return tuple(sorted(out))

    def all_wires(self) -> list[Wire]:
        """Every wire this graph says (the migration's reader of an old
        section counts its placements too, `oldsection.OldSpec`)."""
        return list(self.wires)

    def effect_counts(self) -> dict[str, int]:
        """Effect file → how many instances the chain holds (only files
        with more than one; the highest instance named counts)."""
        out: dict[str, int] = {}
        for e in self.effects:
            out[e.file] = max(out.get(e.file, 1), e.n)
        return {f: n for f, n in out.items() if n > 1}

    def effect_names(self) -> frozenset[str]:
        """Every effect node the section names — by an entry, a wire's
        end, a slot's effect — the ones that exist while it is landed
        (`FxState.hold`)."""
        out = {e.name for e in self.effects}
        out |= {effect_of(name) for w in self.all_wires() for name in (w.src, w.node)
                if wire_node_kind(name, wired=True) == "slot"}
        out |= {name for w in self.all_wires() for name in (w.src, w.node)
                if wire_node_kind(name, wired=True) == "effect"}
        return frozenset(out)

    def to_json(self) -> dict:
        """The section as a loadable patch writes it: `"frame": "wired"`
        first, then its entries in a fixed order (hands by instance,
        effects by file and instance, then later kinds' entries as read),
        its wires, and its keyed nodes when there are any.

        Every hands entry is written, and `laid` on the one whose layer it
        is, `over` too: nothing of it is left for a default to say."""
        nodes: list[dict] = []
        hands = {h.n: h for h in self.hands}
        for n in sorted(hands):
            h = hands[n]
            d: dict[str, Any] = {"kind": "hands"}
            if h.n != 1:
                d["instance"] = h.n
            if h.draw != "solid":
                d["draw"] = h.draw
            if h.n == self.laid_on:
                d["laid"] = self.laid
            nodes.append(d)
        for e in sorted(self.effects, key=lambda e: (e.file, e.n)):
            d = {"kind": "effect", "file": e.file}
            if e.n != 1:                       # (an entry's instance 1 is implied)
                d["instance"] = e.n
            if e.slots != 1:                   # its slots, only when more than one
                d["slots"] = e.slots
            nodes.append(d)
        for kind, got in self.others:
            to = getattr(got, "to_json", None)
            nodes.append(to() if to is not None else {"kind": kind, **dict(got)})
        # the keyed nodes last, and only when there are any (a section with
        # none writes no key)
        tail = {KEYS_KEY: list(self.keys)} if self.keys else {}
        if not self.wires:
            return {FRAME_KEY: WIRED_FRAME, "nodes": nodes, **tail}
        return {FRAME_KEY: WIRED_FRAME, "nodes": nodes,
                "wires": [w.to_json() for w in self.wires], **tail}


def read_graph(section: Any, effects: set[str] | frozenset[str] | None = None) -> GraphSpec:
    """A loadable patch's `graph` section, a wired frame (`"frame":
    "wired"`), → its `GraphSpec`; raises `GraphError` (the reason in
    words) for anything this build cannot read — a section that is no
    wired frame (`UNWIRED_SECTION`: an older file's, which only the
    migration reads), a kind not in `NODE_KINDS` (an old `history`,
    `lookback`, `echo`, `dream` or `copy` entry among them), a key a node
    does not take (an effect's `after` / `into`, the hands' `into`), a
    value out of its choices, two nodes of one instance, `laid` on two
    hands entries. The caller notes it; the section is not read (black),
    nothing filled in.

    A wire or a key this build cannot honour is not a reason to drop the
    graph: it is left out and said in `GraphSpec.notes` (`effects`: the
    effect files on disk, so a wire into `teapot.image` is refused — None
    takes any well-formed effect name); the rest stands."""
    if not isinstance(section, dict):
        raise GraphError(f"not an object but {type(section).__name__}")
    extra = sorted(set(section) - {"nodes", "wires", FRAME_KEY, KEYS_KEY})
    if extra:
        raise GraphError(f"no key {', '.join(map(repr, extra))} (it takes nodes, wires, "
                         "frame and keys)")
    if FRAME_KEY not in section:
        raise GraphError(UNWIRED_SECTION)
    if section[FRAME_KEY] != WIRED_FRAME:
        raise GraphError(FRAME_VALUE.format(value=section[FRAME_KEY]))
    entries = section.get("nodes", [])
    if not isinstance(entries, list):
        raise GraphError("nodes is not a list")
    hands: dict[int, HandsAt] = {}
    laid: dict[int, str] = {}
    found: dict[tuple[str, int], EffectAt] = {}
    others: list[tuple[str, Any]] = []
    declared_hands: set[int] = set()
    for e in entries:
        if not isinstance(e, dict) or not isinstance(e.get("kind"), str):
            raise GraphError(f"a node that names no kind: {e!r}"[:120])
        kind = e["kind"]
        reader = NODE_KINDS.get(kind)
        if reader is None:
            raise GraphError(f"unknown node kind {kind!r} (this build knows "
                             f"{', '.join(sorted(NODE_KINDS))})")
        try:
            got = reader(e)
        except GraphError:
            raise
        except (ValueError, TypeError) as err:
            raise GraphError(str(err)) from err
        if kind == "hands":
            h, how = got
            if h.n in declared_hands:
                raise GraphError(f"two hands nodes of instance {h.n}")
            declared_hands.add(h.n)
            hands[h.n] = h
            if how is not None:
                laid[h.n] = how
        elif kind == "effect":
            key = (got.file, got.n)
            if key in found:
                raise GraphError(f"two effect nodes {key[0]} instance {key[1]}")
            found[key] = got
        else:
            if kind in DECLARED and any(
                    k == kind and o.n == got.n for k, o in others):
                raise GraphError(f"two {kind} nodes of instance {got.n}")
            others.append((kind, got))
    # any hands node may have a layer, so `laid` sits on the entry whose
    # layer is laid — one of them
    if len(laid) > 1:
        raise GraphError(" and ".join(f"hands {n}" for n in sorted(laid))
                         + ": laid twice (one hands entry says how the layer is laid on)")
    # a hands node a wire names (its layer's or its guide's too) is declared
    # by it, as an effect node is: any instance, the first no different
    for w in section.get("wires") or ():
        if not isinstance(w, dict):
            continue
        for end in (w.get("from"), _wire_node(w.get("to"))):
            kind = wire_node_kind(end, wired=True)
            if kind in ("hands", "layer", "guide"):
                n = split_instance(end if kind == "hands" else hands_of(end))[1]
                hands.setdefault(n, HandsAt(n))
    layer = next(iter(laid), min(hands, default=1))
    notes: list[str] = []
    effects_at = tuple(found[k] for k in sorted(found))
    keys = _read_keys(section.get(KEYS_KEY, []), notes)
    spec = GraphSpec(hands=tuple(hands[n] for n in sorted(hands)),
                     laid=laid.get(layer, "over"), laid_on=layer, effects=effects_at,
                     others=tuple(others), notes=tuple(notes), keys=keys)
    try:
        spec.wiring()
    except ValueError as err:
        raise GraphError(str(err)) from err
    if "wires" not in section:
        return spec
    # the wire list — each wire this build cannot honour (no such node or
    # port, a port of another type, two into one port, a loop) is a note and
    # left out; the rest stand
    # the effect files on disk (a node's id names its file)
    present = None if effects is None else frozenset(split_instance(f)[0] for f in effects)
    ctx = _WireCtx(ghosts=frozenset(wired_hands_name(n) for n in hands),
                   effects=None if present is None else present | {e.file for e in effects_at},
                   composites=frozenset(c.name for c in spec.composites()),
                   switches=frozenset(s.name for s in spec.switches),
                   delays=frozenset(d.name for d in spec.delays),
                   resizes=frozenset(r.name for r in spec.resizes),
                   mattes=frozenset(m.name for m in spec.mattes),
                   cuts=frozenset(c.name for c in spec.cuts),
                   segments=frozenset(x.name for x in spec.segments),
                   clouds=frozenset(c.name for c in spec.clouds),
                   handmasks=frozenset(x.name for x in spec.handmasks),
                   bodymasks=frozenset(x.name for x in spec.bodymasks),
                   cameras=frozenset(x.name for x in spec.cameras),
                   instancers=frozenset(x.name for x in spec.instancers),
                   slots=frozenset(x.name for x in spec.slots),
                   scenes=frozenset({"scene", *(x.name for x in spec.scenes)}))
    raw_wires = section.get("wires")
    wires, wire_notes = _read_wires(raw_wires, ctx)
    if ctx.effects is not None and wire_notes:
        wires, wire_notes = _through_missing(raw_wires, ctx, wires, wire_notes, spec,
                                             set(present or ()))
    spec = replace(spec, wires=wires, notes=spec.notes + tuple(wire_notes))
    try:
        spec.wiring()
    except ValueError as err:
        raise GraphError(str(err)) from err
    return spec


def _read_keys(raw: Any, notes: list[str]) -> tuple[str, ...]:
    """The section's `"keys"`: the node names keyed, sorted, each
    once. A list of anything else is refused (`GraphError`); a name that is
    no node of a wired frame is a note and dropped (the rest stands)."""
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        raise GraphError(f"{KEYS_KEY} is not a list of node names")
    out = set()
    for name in raw:
        if wire_node_kind(name, wired=True) is None:
            notes.append(KEY_NOT_A_NODE.format(name=name))
        else:
            out.add(name)
    return tuple(sorted(out))


def _through_missing(raw: Any, ctx: _WireCtx, wires: tuple[Wire, ...],
                     notes: list[str], spec: GraphSpec, files: set[str]
                     ) -> tuple[tuple[Wire, ...], list[str]]:
    """`_read_wires`' result with a run's wires through an effect file this
    machine lacks kept: `channel.a → foo → acid → output.all.image` with
    no `foo` on disk is read as if `foo` were there — the run into All
    outputs, and the faces' run, keep every wire — so the section a save
    writes still holds them for the Mac that has the file, and the
    renderer reads the run through it (the build: `foo` dormant, said, the
    run closed over it). Only the run's wires on an effect whose *file* is
    missing are kept; a wire on any other missing effect stays refused."""
    every, _ = _read_wires(raw, replace(ctx, effects=None))
    probe = replace(spec, wires=every)
    found = [*run_back(probe, f"{ALL_OUTPUTS}.image"),
             *(e for p, f in _faces_ends(probe) for e in run_of(probe, p, f))]
    missing = {e for e in found if split_instance(e)[0] not in files}
    if not missing:
        return wires, notes
    back = {w for w in every if w not in wires and (w.src in missing or w.node in missing)}
    if not back:
        return wires, notes
    stood = set(wires)
    keep = tuple(w for w in (Wire.of(e) for e in raw) if w in stood or w in back)
    return keep, [n for n in notes if not any(n.startswith(f"wire {w} — ") for w in back)]


# the ports a picture goes into (a geometry port or the history's cover is no
# picture): what `reaches` follows
_PICTURE_PORTS = frozenset({"image", "aux", "under", "over", "media", "faces",
                            "hands", "readout", STACK_PORT, *SWITCH_PORTS})


# the words for an effect fed by nothing, the one phrase every place says them in: the builder's dormant
# line, GRAPH's faint node, the FX pane's group and its strip
FED_BY_NOTHING = "fed by nothing"
WIRE_ITS_INPUT = "wire its input"


def runs_unfed(name: str) -> bool:
    """The one rule for an effect (or its slot) that runs with nothing
    wired into its `image`: a generator. Two kinds — a file with no input
    port (`@takes image none`: Point, Line, Rings … the field generators)
    and a file whose Python half says `GENERATOR` (the Mandelbrot,
    `is_generator`). The builder builds such a one over
    nothing (`_Build._effect`), `Effect.generates` draws it, and `unfed`
    leaves it out, so GRAPH and the FX pane never call it fed by nothing.
    Read off the shipped file (`fx.ports_of`, `fx.hook_of`), so it is the same
    answer whoever asks; any other effect fed by nothing is never built. A
    slot is a picture effect's: a field maker's slot has no field node, so
    it never runs."""
    effect = effect_of(name)
    makes, takes = effect_ports(effect)
    if name != effect and makes != IMAGE:
        return False
    if "image" not in takes:
        return True
    from . import fx  # here, not at the top: a hot reload of fx.py is seen

    return _says_generator(fx.hook_of(split_instance(effect)[0]))


def unfed(spec: GraphSpec) -> frozenset[str]:
    """In a wired frame, the effects and slots whose input port nothing is
    wired into — never built, though a path from them may reach a sink. A
    generator (`runs_unfed`: Point, Rings, the Mandelbrot …) is fed by nothing
    by design and is not here; nor is a placed effect."""
    if not getattr(spec, "wired", False):
        return frozenset()
    fed = {w.node for w in spec.all_wires() if w.port == "image"}
    placed = {e.name for e in spec.effects if e.placed}
    names = {e.name for e in spec.effects} | {n for w in spec.all_wires() for n in (w.src, w.node)}
    return frozenset(n for n in names
                     if wire_node_kind(n, wired=True) in ("effect", "slot") and n not in fed
                     and n not in placed and not runs_unfed(n))


def hungry(spec: GraphSpec | None) -> frozenset[str]:
    """The effects and slots among `unfed` wired onward — a picture or a field
    wired out of them — which would run if something were wired in: GRAPH
    says "fed by nothing — wire its input" on such a node and the FX pane
    groups it "fed by nothing", the first reason it does not run (a path
    that also reaches nothing is the next). One wired to nothing at all
    "reaches nothing"."""
    if spec is None or not getattr(spec, "wired", False):
        return frozenset()
    onward = {w.src for w in spec.all_wires() if w.port in _PICTURE_PORTS or w.port == FIELD_PORT}
    # (one with no input to wire — a field generator's slot — reaches nothing)
    return frozenset(n for n in unfed(spec) & onward
                     if "image" in effect_ports(effect_of(n))[1])


def reaches(spec: GraphSpec) -> frozenset[str]:
    """Every node of a wired frame with a path to a sink port
    (`SINK_PORTS`: an output's, All outputs'). A node outside it is
    unreached: kept in the loadable patch, drawn faint ("reaches nothing")
    and never run.

    The walk is seeded by every wire into a sink port, and a node is
    reached when its picture or its geometry goes into a port of a reached
    node. By drawn wires only — the faces read the pattern when `pattern.1 →
    shape.1.faces` says so — and a pin reached (`scene.cover`) reaches its
    node. A delay's `image` is no sink port of its own: what feeds it is
    reached once the delay is, so a delay that feeds nothing is unreached
    and holds no buffer, and a loop through one is followed round once.
    `ground` is no node: it reaches nothing."""
    return _wired_reaches(spec)


def _is_sink(w: Wire) -> bool:
    """Whether wire `w` goes into a sink port of a wired frame (`SINK_PORTS`:
    a whole kind's ports, or one port by its full name)."""
    return any(w.dst == p if "." in p else wire_node_kind(w.node, wired=True) == p
               for p in SINK_PORTS)


def _wired_reaches(spec: GraphSpec) -> frozenset[str]:
    """`reaches` in a wired frame: the fixpoint from the sinks."""
    return _wired_reach(spec.all_wires())


def _wired_reach(wires) -> frozenset[str]:
    """The names a wired frame's `wires` reach from the sinks (`reaches`,
    and the builder's own: it builds only these) — over its drawn wires
    alone, a pin reaching its node."""
    wires = [w for w in wires if w.src != GROUND]
    into: dict[str, list[str]] = {}
    for w in wires:
        into.setdefault(w.node, []).append(w.src)
        if pin_node(w.src) is not None:
            into.setdefault(w.src, []).append(pin_node(w.src))
    # a slot reads its effect's knob fields (`_Build._fields`), so a
    # slot reached reaches what feeds them, its effect reached or not
    slots = {n for w in wires for n in (w.src, w.node)
             if wire_node_kind(n, wired=True) == "slot"}
    for w in wires:
        if w.port in PORT_NAMES or not is_knob_port(w.node, wire_node_kind(w.node, wired=True),
                                                    w.port):
            continue
        for s in slots:
            if effect_of(s) == w.node:
                into.setdefault(s, []).append(w.src)
    todo = [w.src for w in wires if _is_sink(w)]
    got: set[str] = set()
    while todo:
        name = todo.pop()
        if name in got:
            continue
        got.add(name)
        todo.extend(into.get(name, ()))
    return frozenset(got)


def run_back(spec: GraphSpec, end: str) -> tuple[str, ...]:
    """The effects wired one after another into input `end`, first first,
    back to the first source that is no effect — whatever heads them (the
    scene, a composite, a channel)."""
    wires = [w for w in spec.wires if not is_aux(w)]
    run: list[str] = []
    src = next((w.src for w in wires if w.dst == end), None)
    while src is not None and wire_node_kind(src, wired=spec.wired) == "effect" and src not in run:
        run.insert(0, src)
        src = next((w.src for w in wires if w.dst == f"{src}.image"), None)
    return tuple(run)


def _faces_ends(spec: GraphSpec) -> list[tuple[str, str]]:
    """Each (pattern, shape's faces port) pair section `spec`'s wires name:
    the runs a faces' chain may be (`run_of`)."""
    names = {n for w in spec.all_wires() for n in (w.src, w.node)}
    of = {n: m.group(1) for n in names if (m := _ID_RULE.fullmatch(n)) is not None}
    return [(p, f"{s}.faces")
            for p in sorted(n for n, k in of.items() if k == PATTERN_KIND)
            for s in sorted(n for n, k in of.items() if k == SHAPE_KIND)]


def run_of(spec: GraphSpec, head: str = "frame", end: str = "fx.image") -> tuple[str, ...]:
    """The effects wired one after another from `head` to the input `end`,
    in order: `("acid", "wobble")` for `frame → acid → wobble →
    fx.image`. `()` with no such path — a run is effects only, so a switch
    or a composite on the way ends it. The faces' run is
    `run_of(spec, "pattern.1", "shape.1.faces")`. Read off the wire list alone:
    a run is never a placed effect's (`frame` is no place), and a
    placement's `into` an effect of the run is a second wire into its
    `image` that is not the run's."""
    wires = [w for w in spec.wires if not is_aux(w)]
    run: list[str] = []
    src = next((w.src for w in wires if w.dst == end), None)
    while src is not None and src != head:
        if wire_node_kind(src) != "effect" or src in run:
            return ()
        run.insert(0, src)
        src = next((w.src for w in wires if w.dst == f"{src}.image"), None)
    return tuple(run) if src == head else ()


def source_into(wires, port: str, selects: dict[str, int] | None = None) -> str | None:
    """The node whose picture `wires` put into `port` (`pattern.1.media`,
    a composite's `under`) — straight, or through a switch, followed to the
    input its pick selects (`selects`: switch name → 0 off, k `in<k>`) —
    or None: nothing wired, or a switch off or on an unwired input."""
    by_dst = {w.dst: w.src for w in wires}
    src, seen = by_dst.get(port), set()
    while src is not None and wire_node_kind(src) == "switch" and src not in seen:
        seen.add(src)
        try:
            k = int((selects or {}).get(src, 0))
        except (TypeError, ValueError):
            k = 0
        src = by_dst.get(f"{src}.in{k}") if 1 <= k <= len(SWITCH_PORTS) else None
    return src


def channel_into(wires, port: str, selects: dict[str, int] | None = None) -> str | None:
    """The media channel (`"a"` … `"h"`) `source_into` finds feeding
    `port`, or None (nothing, or a picture that is not a channel's own: a
    branch through an effect). Read off the section (the MEDIA page's tags,
    the pattern panel's swatches): `channel.<c>` in a wired frame, `media.<c>`
    before it."""
    src = source_into(wires, port, selects)
    if wire_node_kind(src) == "media" or wire_node_kind(src, wired=True) == "channel":
        return src.partition(".")[2]
    return None


# ---------------------------------------------------------------- in words

def output_ports(wiring: Wiring, n: int, bus_cuts: BusCuts | None = None
                 ) -> dict[str, str | None]:
    """Output `n`'s three ports under a wired frame: each port's source by
    `window_ports` (its own wire, else All outputs' by the bus cable `bus_cuts`
    has standing) — None where nothing is wired or `ground` is."""
    got = window_ports(wiring.wires, n, bus_cuts)
    return {p: None if w is None or w.src == GROUND else w.src for p, w in got.items()}


def _picture_head(wiring: Wiring, src: str | None) -> str | None:
    """`src` back through the effects and slots on its way (their `image`
    wires) to what they start from."""
    into = {x.dst: x.src for x in wiring.wires}
    seen: set[str] = set()
    while src is not None and wire_node_kind(src, wired=True) in ("effect", "slot") \
            and src not in seen:
        seen.add(src)
        src = into.get(f"{src}.image")
    return src


def through_of(wiring: Wiring, n: int, bus_cuts: BusCuts | None = None
               ) -> tuple[str, str | None] | None:
    """(the hands layer output `n` puts through the effects, what it is laid
    over — None: nothing, the hands alone) — its picture a chain
    over a composite whose `over` is a layer, "hands through the effects"
    as wiring — or None. `bus_cuts`: the bus cables standing (`output_ports`)."""
    w = wiring
    head = _picture_head(w, output_ports(w, n, bus_cuts)["image"])
    if wire_node_kind(head or "", wired=True) != "composite":
        return None
    over = next((x.src for x in w.wires if x.dst == f"{head}.over"), None)
    if wire_node_kind(over or "", wired=True) != "layer":
        return None
    return over, next((x.src for x in w.wires if x.dst == f"{head}.under"), None)


def through_layer(wiring: Wiring, n: int, bus_cuts: BusCuts | None = None) -> str | None:
    """The hands layer output `n` puts through the effects (`through_of`), or None."""
    got = through_of(wiring, n, bus_cuts)
    return got[0] if got is not None else None


def in_scene_hands(wiring: Wiring) -> list[int]:
    """The hands nodes wired into the scene, by instance."""
    return sorted(split_instance(x.src)[1] for x in wiring.wires
                  if x.dst == "scene.geometry" and wire_node_kind(x.src, wired=True) == "hands")


def hands_words(wiring: Wiring, sw, n: int = 1, bus_cuts: BusCuts | None = None) -> str:
    """Where output `n`'s hands come from, in words (the OUTPUT page, read
    off the wires): `hands: in the scene`
    (a hands node wired into `scene.geometry`, while its picture shows),
    `hands: through FX` (its picture a chain over the layer laid on:
    `through_layer`) or `hands: over` (a layer on its `hands` port) — with
    the hands node's number when the graph has more than one, `as lines`
    for a node drawn as lines, and how a layer is laid on when it is not
    plainly over (`· depth-aware`, `· added`). `hands: off` with the
    window's hands muted — but an output whose scene holds the hands says
    so whatever its mute. `bus_cuts`: the bus cables standing (`output_ports`)."""
    w = wiring
    inside = in_scene_hands(w)
    thru = through_of(w, n, bus_cuts)
    ports = output_ports(w, n, bus_cuts)
    if (inside and sw.picture and ports["image"] is not None
            and not (thru is not None and thru[1] is None)):
        # the scene holds the hands whatever this window's hands mute says
        # (that mute then mutes only the guide)
        return "hands: " + " · ".join(f"in the scene{_node_words(w, k)}" for k in inside)
    if not sw.hands:
        return "hands: off"
    if thru is not None:
        return f"hands: through FX{layer_words(w, thru[0])}"
    return f"hands: over{layer_words(w, ports['hands'])}"


def _node_words(wiring: Wiring, k: int) -> str:
    """` (2)` when the graph has more than one hands node, ` as lines`."""
    nodes = {h.n: h for h in wiring.nodes()}
    h = nodes.get(k, HandsAt(k))
    return ((f" ({k})" if len(nodes) > 1 else "")
            + (" as lines" if h.draw == "lines" else ""))


def layer_words(wiring: Wiring, layer: str | None = None) -> str:
    """What a hands layer is, after "over" or "through FX": its hands
    node's number when there are two, `as lines`, and its blend when it is
    not plainly over (`· depth-aware`, `· added`); "" for a plain layer.
    `layer` is the wired layer (`hands.2.layer`); None, All outputs'."""
    w = wiring
    if layer is None:
        layer = output_ports(w, 1)["hands"]
    k = (split_instance(hands_of(layer))[1]
         if wire_node_kind(layer or "", wired=True) == "layer" else 1)
    words = _node_words(w, k)
    if blend_words(w.blend):
        words += " · " + blend_words(w.blend)
    return words


def output_placement_words(wiring: Wiring, n: int, scene: bool, hands: bool) -> str:
    """The placed effects one output's picture goes through (the OUTPUT
    page's "shows:" line), each ` · ` and its words: those on
    this output (`palette 2 on output 2 only` reads `palette 2 on this
    output only`), those on a hands layer while it shows them, those on the
    scene's way (the look-back, an effect of the chain) while it shows the
    scene; "" for none. The placements as the wired frame says
    them (`after: hands.layer`, `into: lookback`)."""
    out = []
    for e in wiring.placed:
        where = e.where[1]
        if where.startswith("output."):
            if where == f"output.{n}":
                out.append(f"{_effect_words(e.name)} on this output only")
        elif where == "hands" or where.startswith("hands."):
            if hands:
                out.append(placement_words(e))
        elif scene:
            out.append(placement_words(e))
    return "".join(" · " + w for w in out)


def _effect_words(name: str) -> str:
    """An effect node in words: `palette 1`, `acid 2`."""
    return name.replace(".", " ")


def _node_said(where: str) -> str:
    """A placeable node in words: `the scene`, `the hands`, `hands 2`,
    `the history`, `output 2`, `acid 2` — and the wired frame's ids:
    `lookback`, `hands.1.layer`, `hands.2.layer`, `channel.a`."""
    if where.endswith(".layer") and where.startswith("hands."):
        where = hands_of(where)
    if where == LOOKBACK:
        where = "history"
    if where in ("scene", "hands", "history"):
        return f"the {where}"
    if where.startswith("hands."):
        return "hands " + where.partition(".")[2]
    if where.startswith("output."):
        return "output " + where.partition(".")[2]
    return _effect_words(where)


def placement_words(e: EffectAt) -> str:
    """Where a placed effect sits, in words (the OUTPUT and
    LOOKBACK pages): `palette on the hands`, `acid 2 before the history`
    (after the scene: the history and the capture both read it), `palette
    2 on output 2 only`, `acid 2 into the history only` (the capture
    keeps the scene), `palette after the history`, `palette after acid 2`,
    `palette before acid 2`."""
    w = _effect_words(e.name)
    key, where = e.where
    if where.startswith("output."):
        return f"{w} on {_node_said(where)} only"
    if key == "after":
        if where == "scene":
            return f"{w} before the history"
        if where == "hands" or where.startswith("hands."):
            return f"{w} on {_node_said(where)}"
        return f"{w} after {_node_said(where)}"
    if where in ("history", LOOKBACK):
        return f"{w} into the history only"
    return f"{w} before {_node_said(where)}"


def graph_words(spec: GraphSpec | None, dormant: dict[str, str] | None = None) -> str:
    """The loaded patch's graph in one line (the OUTPUT page): `graph:
    default`, or what it changes — `graph: hands 1 in the scene as lines ·
    hands 2 a layer · acid ×2 · history with the hands`. Then
    each placed effect where it sits (`placement_words`), or — `dormant`,
    the built graph's `Graph.dormant` — why it runs nowhere this frame
    (`palette after hands — no hands layer this frame`)."""
    if spec is None:
        return "graph: default"
    w, parts = spec.wiring(), []
    several = len(w.nodes()) > 1
    for h in w.nodes():
        if h.into == "layer" and h.draw == "solid" and not several:
            continue
        where = "in the scene" if h.into == "scene" else "a layer"
        parts.append(f"hands {h.n} {where}" + (" as lines" if h.draw == "lines" else ""))
    if blend_words(w.blend):
        parts.append("laid " + blend_words(w.blend))
    parts += [f"{f} ×{n}" for f, n in sorted(spec.effect_counts().items())]
    if w.history == "scene+hands":
        parts.append("history with the hands")
    dormant = dormant or {}
    parts += [dormant.get(e.name) or placement_words(e) for e in w.placed]
    parts += [kind for kind, _ in spec.others if kind != "composite"]
    # the wires the graph builds as edges, or why one is dormant
    parts += [dormant.get(str(x)) or wire_words(x) for x in w.wires]
    return "graph: " + (" · ".join(parts) if parts else "default")


def wire_words(w: Wire) -> str:
    """One wire in words (the OUTPUT and LOOKBACK pages):
    `output 2 shows acid 2`, `hands 2 over output 2`, `the guide of the
    hands on output 1`, `the history holds the hands`, `acid 2 reads the
    history`, `the hands over in composite`."""
    src = _node_said(w.src)
    if w.node.startswith("output."):
        out = _node_said(w.node)
        if w.port == "image":
            return f"{out} shows {src}"
        if w.port == "hands":
            return f"{src} over {out}"
        if w.port == DEPTH_PORT:
            return f"the hands on {out} depth-aware against {src}"
        return f"the guide of {src} on {out}"
    if w.node in ("history", LOOKBACK):
        return f"the history holds {src}"
    if wire_node_kind(w.node) == "composite":
        return f"{src} {w.port} in {_effect_words(w.node)}"
    return f"{_effect_words(w.node)} reads {src}"


def output_wires(wiring: Wiring, n: int) -> dict[str, Wire]:
    """Output `n`'s ports the wiring's wires take: port → wire."""
    return {w.port: w for w in wiring.wires if w.node == f"output.{n}"}


class _SizedData:
    """A frame's per-frame `data` at another size: the
    root frame's own dict, each key stored as `(key, size)` — so a node read at
    two sizes is made once at each, and what it made at the frame's size
    (keyed by its bare name) is never the other's."""

    __slots__ = ("data", "size")

    def __init__(self, data: dict, size: tuple[int, int]):
        self.data, self.size = data, size

    def __contains__(self, key) -> bool:
        return (key, self.size) in self.data

    def __getitem__(self, key):
        return self.data[(key, self.size)]

    def __setitem__(self, key, value) -> None:
        self.data[(key, self.size)] = value

    def get(self, key, default=None):
        return self.data.get((key, self.size), default)

    def setdefault(self, key, default=None):
        return self.data.setdefault((key, self.size), default)

    def pop(self, key, *default):
        return self.data.pop((key, self.size), *default)


@dataclass
class Frame:
    """One frame as the nodes see it: the renderer and what
    `Renderer._draw_frame` settled before evaluation (the frame's size
    under the cap, the first output's target to bind again after a
    failure, the chain's state), and what the nodes fill in as they run
    (the hands' layer, the readout, each end's frame texture
    — `frames`, by the `Shown` end's name —, the failures, `stats`, each
    node's per-frame `data`).

    A branch is made at the size its consumer asks
    (`Node.size_for`): `at(size)` is this frame at another size — the
    faces' `FACE_PIC`², the pattern's layer at its channel's own — with
    its own `data` (the root's, keyed `(name, size)`: `_SizedData`), its
    own pool of effect textures (`pool`), a see-through ground and every
    effect pass at `u_opaque` 0 (`opaque`): a picture made there is one
    whose alpha is a face's intensity, never the window's."""

    r: Any                                   # the Renderer (duck-typed: graph.py never imports render)
    ctx: moderngl.Context
    s: Any                                   # the ViewState
    w: int
    h: int
    dpr: float
    t: float
    views: list[View]
    size: tuple[int, int]                    # the frame's pixel size (output 1 under the cap)
    samples: int                             # the scene's MSAA sample count (output 1's)
    target: moderngl.Framebuffer             # output 1's framebuffer …
    vp: tuple[int, int, int, int]            # … and its rect: bound again after a failure
    bg_alpha: float = 1.0
    fx_on: bool = False
    stats: dict = field(default_factory=dict)
    # filled by the nodes
    hands: bool = False                      # the hands' layer drew (a hand shows)
    readout: moderngl.Texture | None = None
    # the `Ghost` whose `readout` is: the hands node that split it out
    readout_ghost: Any = None
    frames: dict[str, moderngl.Texture | None] = field(default_factory=dict)  # end → texture; None: direct
    # the GRAPH page draws the canvas's picture this frame (`Canvas`), and the
    # texture it was given (None: none wired, not asked, or its end failed)
    canvas_wanted: bool = False
    canvas: moderngl.Texture | None = None
    failed: set[str] = field(default_factory=set)            # (by the end's name)
    data: dict[str, Any] = field(default_factory=dict)    # a node's per-frame values, by name
    graph: Graph | None = None
    _users: dict[str, list[int]] | None = None
    # `u_opaque` for the effects' passes painted for this frame
    # (None: the chain's own, the window's ground), the frame this one is
    # at another size of (None: the frame itself), and those it has made
    opaque: int | None = None
    parent: Frame | None = None
    _at: dict[tuple[int, int], Frame] = field(default_factory=dict)
    # each switch's `select` this frame (switch id → 0 off, 1–8 the
    # input), read once by the renderer (`ViewState.selects`): what
    # `SwitchNode.selected` and `Graph.pulled` read — never a rebuild
    selects: dict[str, int] = field(default_factory=dict)

    @property
    def root(self) -> Frame:
        """The frame itself: what `at` made this one from, or this one."""
        return self.parent if self.parent is not None else self

    @property
    def nodes(self) -> dict[str, Any]:
        """Each node's state this frame, by the id its params hang under
        (`ViewState.nodes`: a delay's `view.DelayState` under `delay.1`, a
        keyed node's `view.KeyState` under `<node>.key`) — values, never a
        rebuild (getattr: a view state without the store has none)."""
        return getattr(self.root.s, "nodes", None) or {}

    def state(self, sid: str, default: Any) -> Any:
        """The state stored under `sid` this frame (`nodes`), `default`
        while its params are not declared yet."""
        return self.nodes.get(sid) or default

    def camera_of(self, name: str | None) -> CameraState:
        """Camera node `name`'s state this frame (`nodes`): what a scene
        it is wired into sees through. The default camera for None (no
        camera wired) or while its params are not declared yet."""
        got = self.nodes.get(name) if name is not None else None
        return got if isinstance(got, CameraState) else DEFAULT_CAMERA

    def clear(self, name: str) -> KeyState:
        """Node `name`'s black is clear this frame (its state under
        `<name>.key`), its defaults while its knobs are not declared yet."""
        return self.state(key_state_id(name), _KEY_DEFAULT)

    def at(self, size: tuple[int, int]) -> Frame:
        """This frame at `size` (see the class): made once a frame per
        size, however many consumers ask it."""
        size = (int(size[0]), int(size[1]))
        root = self.root
        got = root._at.get(size)
        if got is None:
            got = root._at[size] = replace(root, size=size, bg_alpha=0.0, opaque=0,
                                           data=_SizedData(root.data, size), parent=root,
                                           _at={}, _users=None)
        return got

    def key(self, name: str):
        """A renderer's texture key for node `name` at this frame's size:
        the name itself at the frame's, `(name, size)` at another."""
        return name if self.parent is None else (name, self.size)

    def pool(self, n: int) -> list[tuple[moderngl.Texture, moderngl.Framebuffer]]:
        """The effects' textures at this frame's size, at least `n`: the
        chain's pool (`FxChain.pool`) at the frame's size, the renderer's
        pool for that size at another (`Renderer.pool_at`)."""
        if self.parent is None:
            return self.r.fx.pool(self.size, n)
        return self.r.pool_at(self.size, n)

    def users(self, end: Node) -> list[int]:
        """The views end `end` feeds this frame (indexes into `views`):
        each output's wired end, settled (`Output.settle`). Asked by the
        ends (`Shown`), which run after the hands' layer —
        whether a hand shows decides where a through output's picture
        comes from. Counted through each window's mutes (a
        window whose picture is muted takes no end), so muting one of two
        windows puts the other back on the direct paint, with no rebuild."""
        if self._users is None:
            users: dict[str, list[int]] = {}
            for out in self.graph.outputs if self.graph is not None else ():
                got, _ = out.settle(self)
                if got is not None:
                    users.setdefault(got.name, []).append(out.index)
            self._users = users
        return self._users.get(end.name, [])

    def timed(self, name: str):
        """``with frame.timed(node.name):`` — the node's GPU time this frame."""
        return self.r._timed(name)


class Node:
    """One node: a unique `name` (the SYSTEM page's line and the timer's
    key), typed input ports (`INPUTS`: port → type) wired to other nodes,
    one output of type `OUTPUT` (None for a sink), and `after`, ordering
    dependencies that carry no image (the capture after every end, each
    delay's write and each output's hands and guide: `Capture.after`).

    `run(frame)` is called once a frame, in the graph's order. A node
    whose picture is a texture overrides `image(frame)` (and `depth` when
    it has one); one that paints into its consumer's framebuffer
    overrides `paint(frame, dst)`. The default `paint` shows the texture
    1:1, so any image can feed any image port."""

    KIND = "node"
    INPUTS: ClassVar[dict[str, str]] = {}      # port → type
    OUTPUT: str | None = None
    TIMED = True              # a line on the SYSTEM page; a geometry's time is its scene's
    SOLID = False             # a geometry drawn opaque, before the see-through shape
    # a node whose picture is a texture it made in `run` (the
    # scene, a layer): `image` None means no picture this frame, and an
    # effect placed after it folds that texture once, in its own `run`
    MAKES = False
    # the image ports that read something besides the picture
    # (a depth, a readout, the face buffer): an effect placed `after` a node
    # leaves these reading the node itself
    REFS: ClassVar[frozenset[str]] = frozenset()
    # the image ports that ask a size of their own, not the
    # frame's (`size_for`: the faces, the pattern's layer) — an effect that
    # only they read is made there and never folded at the frame's size
    SIZED: ClassVar[frozenset[str]] = frozenset()
    # a node that makes a texture (`MAKES`) but draws itself
    # straight into any framebuffer at that framebuffer's size (the
    # pattern's seed): an effect after it paints it, as the faces' chain
    # seeds its first texture, rather than folding its texture
    PAINTS = False
    # what the node says it holds, in
    # words, set in `run` by a node that has any (a delay's "last frame's ·
    # 960×600 half-float") — GRAPH's summary reads it
    said: str = ""
    # a keyed picture laid over another keeps its alpha when it is
    # painted into a consumer (an effect's input, a composite's under), on an
    # opaque window too — the window's own end makes it opaque. Set by the
    # build on a keyed node alone (`_Build._keyed`)
    keeps_alpha: bool = False

    def __init__(self, name: str, after: tuple[Node, ...] = (), **inputs: Node | None):
        unknown = set(inputs) - set(self.INPUTS)
        if unknown:
            raise ValueError(f"{self.KIND} node {name!r}: no port {sorted(unknown)}")
        for port, node in inputs.items():
            want = self.INPUTS[port]
            if node is not None and node.OUTPUT != want:
                raise TypeError(f"{self.KIND} node {name!r}: port {port!r} takes {want}, "
                                f"{node.name!r} makes {node.OUTPUT}")
        self.name = name
        self.inputs: dict[str, Node | None] = {p: inputs.get(p) for p in self.INPUTS}
        self.after = tuple(after)

    def deps(self) -> list[Node]:
        """What must run before this node: its wired inputs, then `after`."""
        return [n for n in self.inputs.values() if n is not None] + list(self.after)

    def run(self, frame: Frame) -> None:
        """This node's work for the frame; nothing by default."""

    def image(self, frame: Frame) -> moderngl.Texture | None:
        """The texture this node made this frame, or None when it paints."""
        return None

    def depth(self, frame: Frame) -> moderngl.Texture | None:
        """The depth beside `image` (the shared camera's), or None."""
        return None

    def alpha(self, frame: Frame) -> float:
        """The opacity this node's picture is laid on at (a layer's)."""
        return 1.0

    def size_for(self, port: str, frame: Frame) -> tuple[int, int]:
        """The size port `port` asks of what feeds it this frame:
        the frame's (`frame.size` — an effect's is its consumer's, the
        frame it is painted for); the faces and the pattern's layer say
        their own (`SIZED`)."""
        return tuple(frame.size)

    def own_size(self, frame: Frame) -> tuple[int, int] | None:
        """The size this node makes its picture at whatever its consumer
        asks: a delay's held size, a resize's, an
        echo's — or None, its consumer decides.
        A consumer of another size gets the picture fitted by `OWN_FIT`."""
        return None

    def reads(self, frame: Frame) -> bool:
        """Whether this node's picture comes from something this frame:
        False only for a channel with nothing on it, and what
        reads only such (`MediaNode`, an `Effect`, a `Composite`) — the
        faces then show the pattern, not black."""
        return True

    def lay(self, frame: Frame, dst: moderngl.Framebuffer, rect: tuple, blend: str,
            opaque: bool, flip: tuple[bool, bool] = (False, False),
            scene_depth: moderngl.Texture | None = None) -> None:
        """This node's picture laid into `dst`'s `rect` with `blend`, at its
        opacity (`Renderer.lay`), depth-aware against `scene_depth` — what
        a Composite or an Output asks of the layer on its `over` port."""
        frame.r.lay(self.image(frame), dst, rect, blend=blend, alpha=self.alpha(frame),
                    opaque=opaque, flip=flip,
                    depth=self.depth(frame) if scene_depth is not None else None,
                    scene_depth=scene_depth)

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        """This node's picture into `dst`'s viewport: the texture 1:1 when
        it made one (nothing when it made none this frame)."""
        tex = self.image(frame)
        if tex is None:
            return
        rect = tuple(dst.viewport)
        opaque = frame.bg_alpha >= 1.0 and not self.keeps_alpha
        frame.r._show(dst, rect, rect, tex, frame.size, opaque, frame.bg_alpha)

    def __repr__(self) -> str:
        wired = ", ".join(f"{p}={n.name if n else None}" for p, n in self.inputs.items())
        return f"{self.KIND}({self.name!r}{', ' + wired if wired else ''})"


# ---------------------------------------------------------------- geometry

class Shape(Node):
    """The 4D shape (`Renderer.draw_shape`): the faces, the edges, the
    points, instanced, painter-sorted, in the shared camera — see-through:
    depth-tested against the solid geometry already drawn, its visible
    surface written after. `draw` draws into whatever is bound — clearing
    it first when it is the scene's only geometry (`clear`).

    `faces`, the faces' one input (`shape.1.faces`). Unwired, or
    wired straight from the `pattern` (or through effects of it all off
    this frame), the faces draw the pattern per face —
    no `FACE_PIC` pass. Wired from anything else, `prepare` paints that
    picture at `FACE_PIC`² (`size_for`, `Frame.at`) into the faces'
    picture (`Renderer._face_picture`, before the scene's target is
    bound), shown per face or in screen space by `shape.1.face_map`: from the
    pattern through effects that is the faces' chain (the
    pattern seeded into the first texture, the effects one after another).
    A picture that reads nothing this frame (a channel empty or lost:
    `Node.reads`) leaves the faces the pattern for that frame, never
    black. `prepare` also hands the scene pass what the pattern's layer
    reads (`PatternNode.layer`, `Renderer._face_layer`).

    The pattern is a wire, `pattern.1 → shape.1.faces` (or
    through effects, a switch …), never read by name. Unwired, the faces
    are plain (`Renderer._face_plain`: no pattern, no media layer — a flat
    face); the media layer handed over is the pattern node's the faces'
    wires lead back to, if any."""

    KIND = "geometry"
    INPUTS: ClassVar[dict[str, str]] = {"faces": IMAGE}
    OUTPUT = GEOMETRY
    TIMED = False
    SIZED: ClassVar[frozenset[str]] = frozenset({"faces"})

    def size_for(self, port: str, frame: Frame) -> tuple[int, int]:
        if port == "faces":
            return (FACE_PIC, FACE_PIC)
        return super().size_for(port, frame)

    def faces(self, frame: Frame) -> Node | None:
        """What the faces' picture is painted from this frame, or None —
        the faces draw the pattern per face: unwired, the pattern itself
        (or effects of it each off this frame), or a picture that reads
        nothing — a switch at off, or picking an unwired input, among them."""
        src = self.inputs.get("faces")
        head = src
        while True:
            if isinstance(head, Effect) and not head.on(frame):
                head = head.inputs["image"]
            elif isinstance(head, SwitchNode):     # the input it picks
                head = head.selected(frame)
            else:
                break
        if head is None or isinstance(head, PatternNode):
            return None
        at = frame.at(self.size_for("faces", frame))
        return src if src.reads(at) else None

    def pattern(self, frame: Frame | None = None) -> PatternNode | None:
        """The pattern node the faces' wires lead back to:
        straight, or through effects and their slots, switches and composites —
        whatever reads it on the way — or None. In a frame a switch is followed
        through the input it picks (`SwitchNode.selected`), as `faces` follows
        it; without one, through each of its inputs."""
        todo, seen = [self.inputs.get("faces")], set()
        while todo:
            n = todo.pop()
            if n is None or id(n) in seen:
                continue
            seen.add(id(n))
            if isinstance(n, PatternNode):
                return n
            if isinstance(n, SwitchNode) and frame is not None:
                todo.append(n.selected(frame))
                continue
            todo.extend(v for _, v in sorted(n.inputs.items(), reverse=True))
        return None

    def prepare(self, frame: Frame) -> None:
        """This frame's faces, this shape's own (`_hand`): its picture
        painted into its own target, its pattern's layer, whether they are
        plain and the pattern node they read. Seen by a second scene this
        frame, the faces made for the first are handed to its pass too, not
        painted again."""
        key = self.name + "#prepared"
        if key in frame.root.data:
            self._hand(frame)
            return
        r = frame.r
        try:
            self._prepare(frame)
        finally:
            frame.root.data[key] = (r._pic, r._face_layer, r._face_plain, r._face_pattern)

    def _hand(self, frame: Frame) -> None:
        """This frame's faces (`prepare`) handed to the scene pass, for this
        shape's draw."""
        got = frame.root.data.get(self.name + "#prepared")
        if got is not None:
            r = frame.r
            r._pic, r._face_layer, r._face_plain, r._face_pattern = got

    def _prepare(self, frame: Frame) -> None:
        r = frame.r
        pattern = self.pattern(frame)
        r._face_layer = None
        r._face_plain = self.inputs.get("faces") is None
        r._face_pattern = pattern.name if isinstance(pattern, PatternNode) else None
        try:
            # (the layer read only for faces that draw: a channel nothing
            # shows is not read)
            if isinstance(pattern, PatternNode) and _faces_on(frame.s, self.name):
                r._face_layer = pattern.layer(frame)
            src = self.faces(frame)
        except Exception as e:  # noqa: BLE001 — the faces' picture must not take the frame down
            r.face_error = f"faces: {type(e).__name__}: {e}"[:160]
            r._pic = None
            return
        paint = None
        if src is not None:
            at = frame.at(self.size_for("faces", frame))

            def paint(dst: moderngl.Framebuffer, src: Node = src, at: Frame = at) -> None:
                src.paint(at, dst)
        r._pic = r._face_picture(frame.s, frame.t, paint, self.name)

    def posed(self, frame: Frame):
        """This frame's pose of the shape (`Renderer.pose_shape`) for the
        camera it is drawn through (`seen_by`): its 4D turn and projection,
        and its painter sort, depth cue and a fractal's cull, which are that
        camera's. Made on the first ask of a frame at this size through
        that camera and kept for every scene that sees it through it."""
        cam = seen_by(frame, self)
        key = (self.name + "#posed", frame.w, frame.h, id(cam))
        got = frame.root.data.get(key)
        if got is None:
            got = frame.root.data[key] = frame.r.pose_shape(frame.s, frame.w, frame.h,
                                                            frame.dpr, frame.t, cam, self.name)
            frame.stats["posed"] = frame.stats.get("posed", 0) + 1
        return got

    def draw(self, frame: Frame, clear: bool = True,
             copies: InstancesState | None = None) -> None:
        """The shape into the scene's target, `copies` of it (an instancing
        node's state: `Instances`; None one copy)."""
        r = frame.r
        more = {} if copies is None else {"copies": copies}
        # this frame's faces (`prepare`), handed to each draw of the shape:
        # an instancing node draws it again after the last draw let them go
        self._hand(frame)
        try:
            if hasattr(r, "pose_shape"):
                # one pose a frame a camera, drawn through this scene's
                r.draw_posed(self.posed(frame), frame.s, seen_by(frame, self), clear=clear,
                             **more)
            else:                        # (a stand-in renderer: the one pass)
                r.draw_shape(frame.s, frame.w, frame.h, frame.dpr, frame.t, clear=clear,
                             name=self.name, **more)
        finally:
            frame.r._pic = None          # handed to that one draw only
            frame.r._face_layer = False  # (and the layer: outside a frame, the wiring's)
            frame.r._face_plain = False  # (and plain faces: outside a frame, as ever)
            frame.r._face_pattern = False   # (and the pattern: outside a frame, PATTERN)


class Hands(Node):
    """The hands as geometry: `Ghost`'s styles (`hands.<n>.style`:
    `hands_parts` … `marionette_parts`) placed by their world pose (the
    Leap calibration, `ghost.calibration`, ∘ the world's offset on the
    node's object) in the scene's camera. `run`
    settles the frame's poses once (`Ghost.settle`: the fades stepped, the
    camera fitted) for every draw of them; `draw` puts them into the bound
    framebuffer as solid geometry — the scene's, before the see-through
    shape (`Ghost.draw_solid`). The hands' layer and the readout draw the
    same settled poses into their own targets.

    Each hands node, `hands.<n>` from 1, is its own `Ghost`
    (`Renderer.ghost_of` its id) over its own `hands.<n>.*` params, drawn
    solid or as lines (`draw`, the loadable patch's graph). Its time is its own SYSTEM line where a scene
    draws it — the consumer edge decides (`Graph.timed`), the node is
    never told — and the layer's otherwise. A draw that raises costs the
    scene nothing: the frame goes on without the hands and its
    `Ghost.error` says why."""

    KIND = "geometry"
    OUTPUT = GEOMETRY
    SOLID = True
    TIMED = False             # timed under its own name by the scene that draws it

    def __init__(self, name: str, after: tuple[Node, ...] = (), draw: str = "solid",
                 **inputs: Node | None):
        if draw not in DRAWS:
            raise ValueError(f"hands {name!r}: draw {draw!r}, one of {', '.join(DRAWS)}")
        super().__init__(name, after, **inputs)
        self.draw_as = draw

    def ghost(self, frame: Frame):
        """This node's `Ghost` (`Renderer.ghost_of`), by its id."""
        return ghost_of(frame.r, self.name)

    def run(self, frame: Frame) -> None:
        w, h = frame.size
        r = frame.r
        frame.data[self.name] = None
        world = getattr(r, "world", None)
        offset = world.offset(self.name) if world is not None and hasattr(world, "offset") else None
        try:
            frame.data[self.name] = self.ghost(frame).settle(
                frame.t, max(w, 1) / max(h, 1), self.camera(frame), offset)
        except Exception as e:  # noqa: BLE001 — a malformed skeleton costs the hands only
            r._hands_failed(e, frame.target, frame.vp, ghost=self.ghost(frame))

    def camera(self, frame: Frame) -> CameraState:
        """The camera the hands are settled through (`run`): the camera of
        the scene that draws them (`seen_through`, the build's), else the
        camera of the scene whose depth their layer is laid against, else
        the default camera. A scene through another camera sees the same
        poses through its own (`draw`)."""
        return frame.camera_of(getattr(self, "seen_through", None))

    def now(self, frame: Frame):
        """This frame's settled (poses, view_proj, eye), or None."""
        return frame.data.get(self.name)

    def prepare(self, frame: Frame) -> None:
        """Nothing before the scene's target is bound."""

    def draw(self, frame: Frame) -> None:
        r, gh = frame.r, self.ghost(frame)
        try:
            now = self.now(frame)
            cam = _pass_camera(r)
            if (cam is not None and cam is not self.camera(frame) and now is not None
                    and hasattr(now, "through")):
                # settled once, seen through this scene's camera
                now = now.through(cam)
            drew = bool(gh.draw_solid(now, lines=True) if self.draw_as == "lines"
                        else gh.draw_solid(now))
            frame.stats["in_scene"] = bool(frame.stats.get("in_scene")) or drew
        except Exception as e:  # noqa: BLE001 — the hands must not take the scene down
            if not gh.error:
                gh.error = f"ghost hands in the scene: {type(e).__name__}: {e}"[:160]
            r._rebind(r.scene.draw_fbo, (0, 0, *frame.size))


# ---------------------------------------------------------------- point cloud
#
# A point-cloud source (the contract of `devices.PointCloud`: N×3
# float32 points, read-only and C-contiguous, a frame id, a timestamp,
# optional N×3 colours) drawn as points in the shared camera, each a
# screen-space quad with a real depth (the point-quad expansion of
# `draw_shape`'s points, one
# instance per point). The renderer is handed the device registry
# (`Renderer.cloud_source`, by `app`, as the hands' tracker is handed to
# `renderer.hands_source`); this module never imports `devices`: the
# source is duck-typed — iterable of devices with `kind` and `role`, and
# a `clouds` mapping ``cloud:<role>`` → the latest cloud with `points`,
# `colors`, `frame`, `t`, `n`. The node is the loadable patch's own
# (`CloudAt`, `{"kind": "cloud", "device": <role>}`), seen where it is wired
# into a scene; its look and pose are its `cloud.<n>.*` params
# (`ViewState.nodes`). No device named, a role with no device, a device not
# open, or a frame not yet published draws nothing and raises nothing.

# the node kind (a declared kind, `CloudAt`)
CLOUD_KIND = "cloud"
# the device kinds that publish a cloud: a recording, a Kinect
CLOUD_DEVICES = ("cloud", "kinect")

CLOUD_EYE_W = f"{EYE_NEAR * 1.2:.6f}"    # render.EYE_W: a point behind the eye is dropped

CLOUD_VS = """
#version 330
in vec2 in_corner;   // per vertex: the quad's corner, (±1, ±1)
in vec3 in_pos;      // per instance: the point, in the cloud's units
in vec3 in_color;    // per instance: its RGB (white when the cloud has none)
uniform mat4 u_vp;   // the eye (geometry.eye_matrix)
uniform mat4 u_model;   // the cloud's units → the world (cloud.scale)
uniform vec2 u_px;   // the target's size, px
uniform float u_size;   // radius, framebuffer px
uniform float u_bright;
uniform float u_colors;  // 1 the cloud's colours, 0 white
out vec2 v_corner;
out vec3 v_color;
void main() {
    vec4 c = u_vp * (u_model * vec4(in_pos, 1.0));
    v_corner = in_corner;
    v_color = mix(vec3(1.0), in_color, u_colors) * u_bright;
    if (c.w < """ + CLOUD_EYE_W + """) {        // behind the eye: nothing
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
        return;
    }
    gl_Position = vec4(c.xy + in_corner * u_size / (0.5 * u_px) * c.w, c.z, c.w);
}
"""

# solid round dots: opaque inside the radius (depth written), nothing outside
CLOUD_FS = """
#version 330
in vec2 v_corner;
in vec3 v_color;
out vec4 f_color;
void main() {
    if (dot(v_corner, v_corner) > 1.0) discard;
    f_color = vec4(clamp(v_color, 0.0, 1.0), 1.0);
}
"""

# a point's quad: two triangles over its corners (render._POINT_CORNERS)
_CLOUD_CORNERS = np.array([(-1, -1), (1, -1), (-1, 1), (1, -1), (1, 1), (-1, 1)],
                          dtype=np.float32)


def cloud_roles(source) -> tuple[str, ...]:
    """The roles of the `CLOUD_DEVICES` `source` lists (a device registry,
    duck-typed), in list order — listed, open or not: what a cloud node's
    device pick offers and what an old loadable patch's clouds are
    migrated to (`graphmigrate.thirteen`). None (no registry) is none."""
    if source is None:
        return ()
    try:
        return tuple(str(d.role) for d in source if getattr(d, "kind", "") in CLOUD_DEVICES)
    except Exception:  # noqa: BLE001 — a registry mid-change costs the clouds, never the frame
        return ()


class _CloudGL:
    """One renderer's GL objects for its clouds: the program and the
    quad's corners, shared, and per node the points' and colours'
    buffers, their vertex array and the (frame, t) they hold — uploaded
    only when that moves. Kept on the renderer (`_cloud_gl`), so a graph
    rebuilt for new switches re-uploads nothing."""

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self.prog = ctx.program(vertex_shader=CLOUD_VS, fragment_shader=CLOUD_FS)
        self.corners = ctx.buffer(_CLOUD_CORNERS.tobytes())
        self.slots: dict[str, dict] = {}

    def upload(self, name: str, cloud) -> dict:
        """`cloud` into node `name`'s buffers when its (frame, t) moved;
        the slot: `vao`, `n`, `key`, `box` (its lo and hi, its own
        units), `uploads` (a count, for the tests)."""
        slot = self.slots.get(name)
        key = (int(cloud.frame), float(cloud.t))
        if slot is not None and slot["key"] == key:
            return slot
        pts = cloud.points
        n = int(pts.shape[0])
        cols = cloud.colors if cloud.colors is not None else np.ones((n, 3), np.float32)
        if slot is None:
            pbuf = self.ctx.buffer(reserve=max(pts.nbytes, 12), dynamic=True)
            cbuf = self.ctx.buffer(reserve=max(pts.nbytes, 12), dynamic=True)
            vao = self.ctx.vertex_array(self.prog, [
                (self.corners, "2f", "in_corner"),
                (pbuf, "3f/i", "in_pos"),
                (cbuf, "3f/i", "in_color")])
            slot = self.slots[name] = {"pbuf": pbuf, "cbuf": cbuf, "vao": vao, "uploads": 0}
        for buf, data in ((slot["pbuf"], pts), (slot["cbuf"], cols)):
            if n:
                arr = np.ascontiguousarray(data, dtype=np.float32)   # sized as written
                buf.orphan(max(arr.nbytes, 12))
                buf.write(arr)
        slot["n"], slot["key"] = n, key
        # its bounding box in its own units (lo, hi), for the copies' cull
        slot["box"] = (np.stack([pts.min(axis=0), pts.max(axis=0)]).astype(np.float64)
                       if n else np.zeros((2, 3)))
        slot["uploads"] += 1
        return slot

    def release(self) -> None:
        """Every GL object (`Renderer.on_reload`: a shader edit lands)."""
        for slot in self.slots.values():
            for k in ("vao", "pbuf", "cbuf"):
                slot[k].release()
        self.slots = {}
        self.corners.release()
        self.prog.release()


_CLOUD_DEFAULT = CloudState()


# what a cloud node says of itself on GRAPH (`PointCloud.said`)
CLOUD_NO_DEVICE = "no device: pick one on its menu"
CLOUD_NOT_LISTED = "{role} is not listed on this Mac"
CLOUD_WAITING = "{role}: waiting for points"


class PointCloud(Node):
    """A point-cloud geometry, a shape with only vertices: the latest frame
    of ``cloud:<role>`` (`Renderer.cloud_source.clouds`) — `role` the device
    its entry names, "" none — as round points in the shared camera. A world
    object placed as the shape is (`view.CloudState` is `view.Placed`, the
    shape's names), and copied by an instancing node wired after it
    (`Instances`): each copy of `Renderer._copies_of` (the field's rows,
    about the cloud's pose, culled by its turned box) draws the cloud once
    at its centre and scale, the cloud's world pose (`placement`: the scale
    `cloud.<n>.scale`, the pan `cloud.<n>.pan.*`) placing the field, each copy
    turned by its pose's orientation (`cloud.<n>.yaw` / `.pitch`, the shape's
    turntable). Solid, like the hands: drawn into the scene before the
    see-through shape, depth tested and depth written. `size` is each
    point's radius in logical px (a whole number of framebuffer pixels
    across, as `draw_shape`'s points), `bright` × the copy's alpha and
    `colors` its colour. The buffer is uploaded only when the cloud's frame
    id (or its publish time, for a device re-opened) moves. Its draw is its
    own SYSTEM line (the node's name); a cloud that is missing draws nothing
    and costs nothing else."""

    KIND = CLOUD_KIND
    OUTPUT = GEOMETRY
    SOLID = True

    def __init__(self, name: str, role: str, after: tuple[Node, ...] = (),
                 **inputs: Node | None):
        super().__init__(name, after, **inputs)
        self.role = role

    @property
    def source(self) -> str:
        """The registry's key for this node's cloud: ``cloud:<role>``."""
        return f"{CLOUD_KIND}:{self.role}"

    def cloud(self, frame: Frame):
        """This frame's cloud, or None (no device named, no registry, no
        device, nothing published yet)."""
        src = getattr(frame.r, "cloud_source", None)
        if src is None or not self.role:
            return None
        try:
            return (getattr(src, "clouds", None) or {}).get(self.source)
        except Exception:  # noqa: BLE001 — a source that raises is a cloud not there
            return None

    def state(self, frame: Frame) -> CloudState:
        """This frame's look and pose (`Frame.state`), else the defaults."""
        return frame.state(self.name, _CLOUD_DEFAULT)

    def prepare(self, frame: Frame) -> None:
        """Nothing before the scene's target is bound."""

    def placement(self, frame: Frame, box: np.ndarray, copies: InstancesState | None = None
                  ) -> tuple[np.ndarray, np.ndarray, Any]:
        """Where this frame draws the cloud, by its world pose (its node's
        pose ∘ the world's offset on its object, `world.World.placed`): the
        view-projection of the camera it is drawn through (`seen_by`) with the
        world's offset about the cloud's position in it, the cloud's turn
        (3×3, its pose's) and its copies' rows `(cx, cy, scale, alpha)` in
        the world — `copies` (an instancing node's state; None one copy)
        about the cloud's pose (`Renderer._copies_of`, culled by `box`, the
        cloud's lo and hi in its own units, turned), the pose's scale and
        position then applied."""
        st = self.state(frame)
        copies = ONE_COPY if copies is None else copies
        w, h = frame.size
        cam = seen_by(frame, self)
        vp = eye_matrix(frame.w, frame.h, cam.pose, cam.fov)
        turn = st.turn()
        corners = np.array([[x, y, z] for x in box[:, 0] for y in box[:, 1]
                            for z in box[:, 2]], dtype=np.float64) @ turn.T
        # (Fit gives each copy room for the cloud's own widest reach, as
        # it gives a shape room for any shape's: `field.SHAPE_EXTENT` per
        # unit of radius, the radius the turned box's farthest corner)
        reach = float(np.linalg.norm(corners, axis=1).max()) if len(corners) else 1.0
        pose = st.pose
        zoom = max(float(pose.scale), 1e-3)
        world = getattr(frame.r, "world", None)
        offset = world.offset(self.name) if world is not None and hasattr(world, "offset") else None
        off = aligned(offset, pose.ql)
        model = posed_model(pose, off)
        inst = frame.r._copies_of(copies, w, h, corners, vp, frame.dpr, model, place=st,
                                  extent=SHAPE_EXTENT * max(reach, 1e-3), camera=cam)
        if len(inst):
            # the rows are about the cloud's pose: placed by its scale and
            # position, into the world
            inst = np.array(inst, dtype=np.float64)
            inst[:, 0] = inst[:, 0] * zoom + float(pose.position[0])
            inst[:, 1] = inst[:, 1] * zoom + float(pose.position[1])
            inst[:, 2] = inst[:, 2] * zoom
        if off is not None:
            # the world's offset, about the cloud's position: model · plain⁻¹
            vp = vp @ model @ np.linalg.inv(posed_model(pose))
        return vp, turn, inst

    def draw(self, frame: Frame, copies: InstancesState | None = None) -> None:
        """The cloud into the scene's target, `copies` of it (an instancing
        node's state: `Instances`; None one copy)."""
        drawn = frame.stats.setdefault("clouds", {})
        drawn[self.name] = 0
        cloud = self.cloud(frame)
        if cloud is None or not getattr(cloud, "n", 0):
            return
        r, ctx = frame.r, frame.ctx
        st = self.state(frame)
        try:
            gl = getattr(r, "_cloud_gl", None)
            if gl is None:
                gl = r._cloud_gl = _CloudGL(ctx)
            slot = gl.upload(self.name, cloud)
            w, h = frame.size
            # the copies, as the shape's (`Renderer._copies_of`, about the
            # cloud's pose), culled by the cloud's box turned — its own
            # units, before its copy's scale
            vp, turn, inst = self.placement(frame, slot["box"], copies)
            p = gl.prog
            p["u_vp"].write(np.asarray(vp, dtype="f4").T.tobytes())
            p["u_px"].value = (float(max(w, 1)), float(max(h, 1)))
            # radius in framebuffer px (× dpr), the diameter a whole number
            # of pixels — draw_shape's points' rounding
            rad = max(float(st.size), 0.0) * frame.dpr
            p["u_size"].value = math.floor(2.0 * rad + 0.5) / 2.0
            p["u_colors"].value = 1.0 if st.colors else 0.0
            bright = max(float(st.bright), 0.0)
            ctx.enable(moderngl.DEPTH_TEST | moderngl.BLEND)
            ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
            model = np.eye(4)
            for cx, cy, k, alpha in inst:
                model[:3, :3] = float(k) * turn
                model[0, 3], model[1, 3] = float(cx), float(cy)
                p["u_model"].write(model.astype("f4").T.tobytes())
                p["u_bright"].value = bright * float(alpha)
                slot["vao"].render(moderngl.TRIANGLES, vertices=6, instances=slot["n"])
            drawn[self.name] = slot["n"] * len(inst)
        except Exception as e:  # noqa: BLE001 — a cloud must not take the scene down
            frame.stats["cloud_error"] = f"{self.name}: {type(e).__name__}: {e}"[:160]
        finally:
            ctx.disable(moderngl.DEPTH_TEST)
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA


def cloud_said(role: str, source) -> str:
    """What cloud node naming device `role` says of itself, from the device
    registry `source` (duck-typed, as `cloud_roles`): none named, a role
    this Mac does not list, one listed and not yet publishing — or "" when
    its points are there (the node's GPU line says the rest)."""
    if not role:
        return CLOUD_NO_DEVICE
    if role not in cloud_roles(source):
        return CLOUD_NOT_LISTED.format(role=role)
    try:
        got = (getattr(source, "clouds", None) or {}).get(f"{CLOUD_KIND}:{role}")
    except Exception:  # noqa: BLE001 — a source that raises is a cloud not there
        got = None
    if got is None or not getattr(got, "n", 0):
        return CLOUD_WAITING.format(role=role)
    return ""


# ---------------------------------------------------------------- instancing


INSTANCES_UNFED = "{name} is fed by nothing here: wire a shape or a point cloud into it"


class Instances(Node):
    """An instancing node, `instances.<n>`: the copies of the geometry wired
    into its `geometry` (a shape or a point cloud), itself geometry a scene
    draws. Its state (`view.InstancesState`: `instances.<n>.*`) says how
    many, laid out how (`field.py`) and moving how; the geometry draws them
    about its own pose (`Shape.draw`, `PointCloud.draw`: `copies`), so the
    pose places the whole field. Solid or see-through as its geometry is:
    a cloud's copies are drawn with the solids, the shape's after them. Its
    time is its scene's."""

    KIND = INSTANCES_KIND
    INPUTS: ClassVar[dict[str, str]] = {"geometry": GEOMETRY}
    OUTPUT = GEOMETRY
    TIMED = False

    def __init__(self, name: str, after: tuple[Node, ...] = (), **inputs: Node | None):
        super().__init__(name, after, **inputs)
        self.SOLID = bool(getattr(self.inputs["geometry"], "SOLID", False))

    def state(self, frame: Frame) -> InstancesState:
        """This frame's copies (`Frame.state`), else one copy."""
        got = frame.state(self.name, ONE_COPY)
        return got if isinstance(got, InstancesState) else ONE_COPY

    def prepare(self, frame: Frame) -> None:
        """The geometry's own prepare (the shape's faces' picture) — none for
        no copies, which draw nothing."""
        g = self.inputs["geometry"]
        if isinstance(g, (Shape, PointCloud)) and int(self.state(frame).count) > 0:
            g.prepare(frame)

    def draw(self, frame: Frame, clear: bool = True) -> None:
        """The geometry `copies` times (`state`); with none wired, the clear alone."""
        g = self.inputs["geometry"]
        if isinstance(g, PointCloud):
            g.draw(frame, copies=self.state(frame))
        elif isinstance(g, Shape):
            g.draw(frame, clear=clear, copies=self.state(frame))
        elif clear:
            frame.r.clear_scene()


# ---------------------------------------------------------------- end point cloud
def ghost_of(r, name: str):
    """The `Ghost` that draws hands node `name` (`Renderer.ghost_of`)."""
    return r.ghost_of(name)


# ---------------------------------------------------------------- scene

def _pass_camera(r) -> CameraState | None:
    """The current scene pass's camera (`ScenePass.camera`), or None outside
    a renderer's scene pass."""
    now = getattr(r, "scene_pass_now", None)
    return now().camera if now is not None else None


def seen_by(frame: Frame, node: Node) -> CameraState:
    """The camera geometry `node` is drawn through now: the current scene
    pass's (`ScenePass.camera`), else, outside any scene's pass, the camera
    of the scene that draws it (`seen_through`, the build's), else the
    default camera."""
    cam = _pass_camera(frame.r)
    return frame.camera_of(getattr(node, "seen_through", None)) if cam is None else cam


def eye_of_frame(frame: Frame, node: Node | None = None) -> np.ndarray:
    """The view-projection geometry `node` is drawn through now (`seen_by`;
    None: the current scene pass's camera, else the default camera), at the
    frame's size."""
    cam = seen_by(frame, node) if node is not None else _pass_camera(frame.r)
    cam = DEFAULT_CAMERA if cam is None else cam
    return eye_matrix(frame.w, frame.h, cam.pose, cam.fov)


def _in_pass(r, name: str):
    """Scene `name`'s pass current for a block (`Renderer.scene_pass`); a
    stand-in renderer with none, nothing."""
    get = getattr(r, "scene_pass", None)
    return get(name) if get is not None else contextlib.nullcontext()


def _target_of(r, name: str):
    """Scene `name`'s `SceneTarget` (`Renderer.scene_pass_of`); a stand-in's one."""
    get = getattr(r, "scene_pass_of", None)
    return get(name).target if get is not None else r.scene


def _geometry_port(i: int) -> str:
    """A scene's i-th geometry port: `geometry`, `geometry.2`, … (the
    naming rule's marker form)."""
    return "geometry" if i == 0 else f"geometry.{i + 1}"


class Scene(Node):
    """The scene: its geometries into the renderer's `SceneTarget` (colour
    and depth, at the frame's size and output 1's sample count), resolved
    into its texture. Any number of geometries, one port each
    (`geometry`, `geometry.2`, …): the solid ones first (the hands, depth
    written), then the see-through shape, painter-sorted and depth-tested
    against them (the depth pass then writes its visible surface). The
    scene clears once, before any of them. The blank texture takes the sampler units first, so the scene
    texture is never bound while it is the target.

    `ground`, the alpha the scene clears to when not the
    window's ground (`Renderer.scene_ground`): 0 when it is laid over
    another picture (a composite's `over`: `_Build.laid_over`), so it is a
    premultiplied layer that picture shows through; None, the window's
    (`bg_alpha`)."""

    KIND = "scene"
    OUTPUT = IMAGE
    MAKES = True

    def __init__(self, name: str, geometries: tuple[Node, ...] | list[Node] = (),
                 after: tuple[Node, ...] = (), ground: float | None = None,
                 camera: str | None = None, **inputs: Node | None):
        geoms = list(geometries)
        if "geometry" in inputs:
            geoms.insert(0, inputs.pop("geometry"))
        self.INPUTS = {_geometry_port(i): GEOMETRY for i in range(max(len(geoms), 1))}
        super().__init__(name, after, **{_geometry_port(i): g for i, g in enumerate(geoms)},
                         **inputs)
        self.ground = ground
        # the camera node wired into its `camera` (None: the default camera)
        self.camera = camera

    def geometries(self) -> list[Node]:
        return [g for g in self.inputs.values() if g is not None]

    def run(self, frame: Frame) -> None:
        r = frame.r
        # each scene its own pass — its target, its cover, its
        # face state, its ground and its camera (`Frame.camera_of`)
        with _in_pass(r, self.name) as sp:
            if sp is not None:
                sp.camera = frame.camera_of(self.camera)
            self._run_in(frame)

    def _run_in(self, frame: Frame) -> None:
        r = frame.r
        if self.ground is not None:
            r.scene_ground = self.ground
        try:
            self._run(frame)
        finally:
            if self.ground is not None:
                r.scene_ground = None
            # (the faces' layer and picture the shape's
            # `prepare` set are this pass's alone — a solid's draw that
            # raises before the shape's own draw must not leave them stale)
            r._pic = None
            r._face_layer = False
            r._face_pattern = False

    def _run(self, frame: Frame) -> None:
        r, ctx = frame.r, frame.ctx
        r.scene.ensure(frame.size, frame.samples)
        # (the faces the last pass left are this frame's only
        # if a shape draws them again — the cover of a scene with none is
        # empty; each shape's draw adds its own)
        r._face_verts, r._copies, r._covers = 0, 0, ()
        for unit in range(4):
            r._blank.use(location=unit)
        geometries = self.geometries()
        solids = [g for g in geometries if g.SOLID]
        # the faces' picture is made before the scene's timer
        # starts — a branch on the faces times its own nodes (queries never
        # nest), and its passes are its own lines on SYSTEM
        rest = [g for g in geometries if not g.SOLID]
        for g in rest:
            g.prepare(frame)
        if not solids:
            # one clear, then every see-through geometry over it
            with frame.timed(self.name):
                r.scene.draw_fbo.use()
                ctx.viewport = (0, 0, *frame.size)
                r.clear_scene()
                for g in geometries:
                    g.draw(frame, clear=False)
                r.scene.resolve()
            return
        with frame.timed(self.name):
            r.scene.draw_fbo.use()
            ctx.viewport = (0, 0, *frame.size)
            r.clear_scene()
        for g in solids:                  # solid first, depth written
            with frame.timed(g.name):
                g.draw(frame)
        with frame.timed(self.name):
            for g in rest:                # then the see-through shape
                g.draw(frame, clear=False)
            r.scene.resolve()

    def image(self, frame: Frame) -> moderngl.Texture | None:
        return _target_of(frame.r, self.name).tex

    def depth(self, frame: Frame) -> moderngl.Texture | None:
        """The scene's depth at the frame's size, resolved out of the
        multisampled target on the first ask of a frame."""
        key = self.name + "#depth"
        if key not in frame.data:
            frame.data[key] = _target_of(frame.r, self.name).depth_texture()
        return frame.data[key]


def shown_scene(graph: Any, n: int = 1) -> Scene | None:
    """The scene output `n`'s picture shows: the first scene its `image` is
    made from, breadth first through each node's inputs in port order (a
    switch's every input, whichever it picks; a delay's, the picture its
    write takes, `DelayWrite`); None when it shows none, or the graph has
    no such output."""
    nodes = getattr(graph, "nodes", {})
    out = nodes.get(f"output.{n}")
    if out is None:
        return None
    writes = {w.delay: w for w in nodes.values() if isinstance(w, DelayWrite)}
    todo, seen = [out.inputs.get("image")], set()
    while todo:
        node, todo = todo[0], todo[1:]
        if node is None or id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, Scene):
            return node
        todo += list(node.inputs.values())
        if isinstance(node, Delay) and node.name in writes:
            todo.append(writes[node.name].inputs.get("image"))
    return None


def shown_camera(graph: Any, s: Any, n: int = 1) -> CameraState:
    """The camera of the scene output `n`'s picture shows in `graph`
    (`shown_scene`), its state in view state `s`'s store; the default camera
    when it shows none, its scene has no camera wired, or the store holds
    none yet. What a consumer outside any scene's pass sees through on that
    output."""
    name = getattr(shown_scene(graph, n), "camera", None)
    got = getattr(s, "nodes", {}).get(name) if name is not None else None
    return got if isinstance(got, CameraState) else DEFAULT_CAMERA


# ---------------------------------------------------------------- media

def alpha_of(frame: Frame, of: str) -> float:
    """The under alpha of composite `of` this frame (`Frame.nodes`),
    held to 0…1; 1 for a composite with no state."""
    st = frame.nodes.get(of)
    got = getattr(st, "under_alpha", 1.0) if st is not None else 1.0
    return min(max(float(got), 0.0), 1.0)


class MediaNode(Node):
    """A media channel's picture: `media.<c>`, the channel's
    texture fitted to the frame (`channel.<c>.fit`: cover, contain, stretch)
    by one small pass into a texture of the renderer's
    (`Renderer._media_fit`), premultiplied — so it keeps the `IMAGE` port's
    contract, a colour picture at the frame's size, and any image port may
    read it: an output's, an effect's, the history's, a composite's.

    Made once a frame however many read it, and only when one does: the
    picture is pulled by its first consumer (`image`), so a channel whose
    readers do not run this frame is neither read nor uploaded (the
    channel plays on in `MediaState.poll`). A channel with no picture (an
    empty slot, a file still decoding, a feed lost) is transparent black,
    never a wait.

    `alpha_of` names the composite whose `under` this channel is wired
    straight into, its under alpha folded into the picture in a fit of the
    composite's own — or None for 1 (a wire's)."""

    KIND = "media"
    OUTPUT = IMAGE
    MAKES = True

    def __init__(self, name: str, channel: str, after: tuple[Node, ...] = (),
                 alpha_of: str | None = None):
        if channel not in MEDIA_CHANNELS or len(channel) != 1:
            raise ValueError(f"media node {name!r}: channel {channel!r}, one letter "
                             "a to z")
        super().__init__(name, after)
        self.channel = channel
        self.alpha_of = alpha_of
        # the graph's name this channel is keyed under (black is
        # clear, `Wiring.keys`) — keyed in its own fit pass, no pass more —
        # or None
        self.keyed: str | None = None

    def opacity(self, frame: Frame) -> float:
        """The opacity folded into the picture this frame: the `alpha_of`
        field's, held to 0…1 (1 with none)."""
        if self.alpha_of is None:
            return 1.0
        return alpha_of(frame, self.alpha_of)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        key = self.name + "#image"
        if key not in frame.data:
            fit = getattr(frame.r, "_media_fit", None)
            with frame.timed(self.name):
                if fit is None:
                    frame.data[key] = None
                else:
                    # a composite's partial fit in a target of its own
                    # (`scope`); a wire's in the shared one
                    scope = {"scope": self.alpha_of} if self.alpha_of is not None else {}
                    if self.keyed is not None:
                        scope["key"] = frame.r.key_of(frame.clear(self.keyed))
                    frame.data[key] = fit(self.channel, frame.size, self.opacity(frame), **scope)
        return frame.data[key]

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        """The picture 1:1 into `dst` — or the ground, when there is none
        (a renderer from before the media), so a consumer never shows what
        `dst` held."""
        if self.image(frame) is not None:
            super().paint(frame, dst)
            return
        rect = tuple(dst.viewport)
        dst.use()
        frame.ctx.viewport = rect
        frame.ctx.clear(0.0, 0.0, 0.0, frame.bg_alpha, viewport=rect)


    def reads(self, frame: Frame) -> bool:
        get = getattr(frame.r, "media_texture", None)
        return get is not None and get(self.channel) is not None


def picture(frame: Frame, node: Node, dtype: str = "f1") -> moderngl.Texture | None:
    """`node`'s picture at `frame`'s size as a texture: the
    one it made, else painted once a frame into a texture of the
    renderer's under its name (`Frame.key`) — what a consumer that binds a
    picture reads (the pattern's layer, a branch under the scene).
    `dtype` the texture's ("f2", half-float, for a picture that must
    not quantise), kept under its own key beside the RGBA8 one."""
    tex = node.image(frame)
    if tex is not None:
        return tex
    key = node.name + "#picture" + ("" if dtype == "f1" else "." + dtype)
    if key not in frame.data:
        # (the RGBA8 call as it always was: a stand-in renderer's too)
        tex, fbo = (frame.r._frame_target(frame.key(key), frame.size) if dtype == "f1"
                    else frame.r._frame_target(frame.key(key), frame.size, dtype=dtype))
        fbo.viewport = (0, 0, *frame.size)
        node.paint(frame, fbo)
        frame.data[key] = tex
    return frame.data[key]


def _head(node: Node | None, frame: Frame | None = None) -> Node | None:
    """The node a run of effects starts from (`node` itself if no effect)
    — and, given the `frame`, through each switch to the input it picks
    then (None at off)."""
    while True:
        if isinstance(node, Effect):
            node = node.inputs["image"]
        elif frame is not None and isinstance(node, SwitchNode):
            node = node.selected(frame)
        else:
            return node


class PatternNode(Node):
    """The face pattern as a picture: `pattern.1`, a wire's
    source — what face 0 shows, the pattern and its media layer over it,
    premultiplied by its intensity (the faces' chain's seed) — and the
    layer's one input, `media` (`pattern.1.media`). Its values are its
    state's (`view.PatternState`, `pattern.1.*`).

    `channel`: the channel wired straight into `media` — read raw, as the
    faces read it (`Renderer._channel_layer`: the texture at its
    own size, no fit pass, no node of its own). Any other picture on
    `media` is a branch, made at its head's own size (`size_for`: a
    channel's texture size, else `FACE_PIC`²) so its aspect is the
    channel's.

    It paints itself straight into any framebuffer (`PAINTS`: the seed
    drawn there, `Renderer._pattern_into`) — so the faces' run from it is
    the faces' chain — and makes `FACE_PIC`² for a
    consumer that binds a texture (`image`, `Renderer._pattern_picture`)."""

    KIND = "pattern"
    INPUTS: ClassVar[dict[str, str]] = {"media": IMAGE}
    OUTPUT = IMAGE
    MAKES = True
    PAINTS = True
    TIMED = False                 # its time is the scene's, or its consumer's
    SIZED: ClassVar[frozenset[str]] = frozenset({"media"})

    def __init__(self, name: str, after: tuple[Node, ...] = (),
                 channel: str = "", **inputs: Node | None):
        if channel and (channel not in MEDIA_CHANNELS or len(channel) != 1):
            raise ValueError(f"pattern node {name!r}: channel {channel!r}, one letter "
                             "a to z")
        super().__init__(name, after, **inputs)
        self.channel = channel

    def size_for(self, port: str, frame: Frame) -> tuple[int, int]:
        if port != "media":
            return super().size_for(port, frame)
        head = _head(self.inputs["media"], frame)
        # a head with a size of its own (a delay's, a resize's)
        # is made there, as a channel's texture is
        own = head.own_size(frame) if head is not None else None
        if own is not None:
            return tuple(own)
        get = getattr(frame.r, "media_texture", None)
        tex = get(head.channel) if isinstance(head, MediaNode) and get is not None else None
        return tuple(tex.size) if tex is not None else (FACE_PIC, FACE_PIC)

    def layer(self, frame: Frame) -> tuple[moderngl.Texture, bool] | None:
        """What the pattern's media layer draws this frame — (the texture,
        whether its rows are in GL's order) — or None, the layer off: the
        raw channel `channel` names (or a switch picks), or the
        branch's picture at its head's size (rendered: GL's order). Once a
        frame (the root frame's)."""
        root = frame.root
        key = self.name + "#layer"
        if key not in root.data:
            got = None
            src = self.inputs["media"]
            if float(pattern_of(root.s, self.name).media_alpha) <= 0.0:
                pass                       # the layer off: nothing read for it
            elif self.channel:
                get = getattr(root.r, "_channel_layer", None)
                got = get(self.channel) if get is not None else None
            elif src is not None:
                # through a switch, the input it picks — a channel
                # picked is read raw, as one wired straight in
                while isinstance(src, SwitchNode):
                    src = src.selected(root)
                if isinstance(src, MediaNode):
                    get = getattr(root.r, "_channel_layer", None)
                    got = get(src.channel) if get is not None else None
                elif src is not None:
                    at = root.at(self.size_for("media", root))
                    if src.reads(at):
                        tex = picture(at, src)
                        got = (tex, True) if tex is not None else None
            root.data[key] = got
        return root.data[key]

    def image(self, frame: Frame) -> moderngl.Texture | None:
        key = self.name + "#image"
        if key not in frame.data:
            frame.data[key] = frame.r._pattern_picture(frame.s, frame.t, self.layer(frame),
                                                       self.name)
        return frame.data[key]

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        frame.r._pattern_into(dst, frame.s, frame.t, self.layer(frame), self.name)


class SwitchNode(Node):
    """A switch: `switch.1`, `switch.2` …, eight
    picture inputs `in1` … `in8` and one picture out — the input its
    `switch.<n>.select` picks this frame (`Frame.selects`: 0 off, k the
    input `in<k>`), passed through at the size its consumer asks. A
    cut: no pass, no texture of its own — `image`, `paint`, `alpha`,
    `depth` and `reads` are the picked input's.

    Off, or picking an input nothing is wired to, it reads nothing
    (`reads` False, `image` None): the faces then show the pattern, a
    composite's under the ground, an output its ground. Only the picked input's branch
    is made: what feeds the others is pulled by no consumer this frame,
    and `Graph.evaluate` runs none of their folds (`Graph.pulled`)."""

    KIND = "switch"
    INPUTS: ClassVar[dict[str, str]] = {p: IMAGE for p in SWITCH_PORTS}
    OUTPUT = IMAGE
    TIMED = False                 # no pass of its own: its time is its input's

    def index(self, frame: Frame) -> int:
        """The input picked this frame, 1–8, or 0 (off; a value out of
        range is off)."""
        sel = getattr(frame, "selects", None) or {}
        try:
            k = int(sel.get(self.name, 0))
        except (TypeError, ValueError):
            return 0
        return k if 1 <= k <= len(SWITCH_PORTS) else 0

    def selected(self, frame: Frame) -> Node | None:
        """The node on the picked input this frame, or None (off, or that
        input unwired)."""
        k = self.index(frame)
        return self.inputs[SWITCH_PORTS[k - 1]] if k else None

    def reads(self, frame: Frame) -> bool:
        src = self.selected(frame)
        return src is not None and src.reads(frame)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        src = self.selected(frame)
        return src.image(frame) if src is not None else None

    def depth(self, frame: Frame) -> moderngl.Texture | None:
        src = self.selected(frame)
        return src.depth(frame) if src is not None else None

    def alpha(self, frame: Frame) -> float:
        src = self.selected(frame)
        return src.alpha(frame) if src is not None else 1.0

    def own_size(self, frame: Frame) -> tuple[int, int] | None:
        """Its pick's: a cut passes the picture as it is made."""
        src = self.selected(frame)
        return src.own_size(frame) if src is not None else None

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        """The picked input painted into `dst` — or the ground with none,
        so a consumer never shows what `dst` held (as an empty channel)."""
        src = self.selected(frame)
        if src is not None:
            src.paint(frame, dst)
            return
        rect = tuple(dst.viewport)
        dst.use()
        frame.ctx.viewport = rect
        frame.ctx.clear(0.0, 0.0, 0.0, frame.bg_alpha, viewport=rect)


# ---------------------------------------------------------------- delay

class Delay(Node):
    """A delay's picture: `delay.1`, `delay.2` …,
    what came into its `image` last frame — z⁻¹. No inputs: its picture is
    the read side of a half-float pair the renderer holds under its name
    (`Renderer.delay_pair`, `render.DelayPair`), written last frame by its
    other half, `DelayWrite`, and swapped at the start of this one
    (`Renderer._turn_delays`). So a loop through it is no dependency, and
    no pass ever reads the texture it writes.

    It reads nothing (`reads` False: the faces show the pattern, an output
    its ground) on the first frame and in any frame after one nothing was
    written: strict z⁻¹, never a stale picture. Its own size is the read
    side's (`own_size`): a consumer of another size gets it
    fitted by cover (`OWN_FIT`, `Renderer._refit`) — painted (`paint`) or,
    for one that binds a texture (`image`), refitted once a frame into a
    half-float target of its own (`<name>#fit`), so the `IMAGE` contract
    (a picture at the frame's size) holds for every consumer."""

    KIND = "delay"
    INPUTS: ClassVar[dict[str, str]] = {}
    OUTPUT = IMAGE
    TIMED = False                 # no pass of its own: its write's is `delay(write)`
    read_as_stack = False         # a reader takes it as a stack (`_Build._stacks`)

    def _read(self, frame: Frame) -> moderngl.Texture | None:
        """The read side's texture while the pair holds a frame, else None
        (getattr: a renderer with no delays has none)."""
        get = getattr(frame.r, "delay_pair", None)
        pair = get(self.name) if get is not None else None
        if pair is None or not pair.holds or pair.read is None:
            return None
        return pair.read[0]

    def own_size(self, frame: Frame) -> tuple[int, int] | None:
        tex = self._read(frame)
        return tuple(tex.size) if tex is not None else None

    def reads(self, frame: Frame) -> bool:
        return self._read(frame) is not None

    def values(self, frame: Frame):
        """Its rate and its depth this frame (`Frame.state`),
        else the defaults (every frame, depth 1)."""
        return frame.state(self.name, _DELAY_DEFAULT)

    def stack(self, frame: Frame) -> dict[str, Any] | None:
        """What a reader of its stack binds this frame — its kept
        frames at its depth, newest first, with their ages (`DelayStack.read`)
        — or None while it keeps none. Asking keeps the stack (a reader's ask
        makes it, `Renderer.delay_stack`); it fills from the next frame."""
        get = getattr(frame.r, "delay_stack", None)
        if get is None:
            return None
        got = get(self.name).read(int(getattr(self.values(frame), "depth", 1)))
        return got

    def run(self, frame: Frame) -> None:
        tex = self._read(frame)
        self.said = (f"last frame's · {tex.size[0]}×{tex.size[1]} half-float"
                     if tex is not None else "nothing yet")
        pair = (getattr(frame.r, "_delays", None) or {}).get(self.name)
        st = getattr(pair, "stack", None)
        if st is not None:
            depth = int(getattr(self.values(frame), "depth", 1))
            self.said = st.error or f"{self.said} · keeps {min(len(st.entries), depth)} of {depth}"

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        """Last frame's picture laid into `dst` by cover — or the ground
        while it holds none, so a consumer never shows what `dst` held."""
        tex = self._read(frame)
        if tex is not None:
            frame.r._refit(tex, dst, fit=OWN_FIT)
            return
        rect = tuple(dst.viewport)
        dst.use()
        frame.ctx.viewport = rect
        frame.ctx.clear(0.0, 0.0, 0.0, frame.bg_alpha, viewport=rect)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        tex = self._read(frame)
        if tex is not None and tuple(tex.size) == tuple(frame.size):
            return tex
        key = self.name + "#fit"
        if key not in frame.data:
            out, fbo = frame.r._frame_target(frame.key(key), frame.size, dtype="f2")
            fbo.viewport = (0, 0, *frame.size)
            if tex is not None:
                frame.r._refit(tex, fbo, fit=OWN_FIT)
            else:
                fbo.use()
                frame.ctx.viewport = (0, 0, *frame.size)
                frame.ctx.clear(0.0, 0.0, 0.0, 0.0)
            frame.data[key] = out
        return frame.data[key]


# (the rate of a delay with none this frame: every frame)
_DELAY_DEFAULT = DelayState()


def delay_due(pair: Any, st: DelayState, t: float, beat: float, epoch: int = 0) -> bool:
    """Whether a delay takes its picture this frame (and books the next).
    The first picture, and any after the pair holds nothing, is always taken.
    `frames`: every Nth frame (N = 1: every frame, strict z⁻¹). `Hz`: a phase
    advanced each frame by the time since the last × the rate *now* (so a
    modulated rate speeds and slows it, never jumps it), a picture on each
    whole cycle; above the frame rate is every frame. Tempo units: the cell
    of the beat grid (beats ÷ the unit's beats) in the clock's `epoch` — a
    downbeat placed (`Clock.trigger`) is a new grid, so its first frame takes
    a picture — on the first frame inside each cell, so a tempo change never
    stalls it."""
    mode = DELAY_EVERY[min(max(int(st.every), 0), len(DELAY_EVERY) - 1)]
    if mode == "frames":
        n = max(int(st.frames), 1)
        pair.since += 1
        due = n <= 1 or not pair.holds_any or pair.since >= n
        if due:
            pair.since = 0
        return due
    if mode == "Hz":
        last, pair.last_t = pair.last_t, t
        if last is not None and t > last:
            pair.phase += (t - last) * max(float(st.hz), 1e-3)
        cell = math.floor(pair.phase)
        due = not pair.holds_any or cell != pair.cell
        pair.cell = cell
        return due
    cell = (epoch, math.floor(beat / DELAY_BEATS[mode]))
    due = not pair.holds_any or cell != pair.cell
    pair.cell = cell
    return due


class DelayWrite(Node):
    """A delay's other half: `<delay>(write)`, its `image`
    input painted into the pair's write side once a frame — before the
    capture (`Capture.after`, as each `Shown` end is) — at the size it holds
    (`held`: its input's own size, else the frame's), cleared to
    transparent black first. An input that reads nothing this frame leaves
    the pair unwritten: next frame the delay reads nothing, as a
    channel with nothing on it does. A size change makes the write side again and
    leaves the read side, so the next frame still reads the one before,
    fitted. Timed: the SYSTEM line `delay(write)`."""

    KIND = "delay"
    INPUTS: ClassVar[dict[str, str]] = {"image": IMAGE}
    OUTPUT = None
    TIMED = True
    SIZED: ClassVar[frozenset[str]] = frozenset({"image"})

    def __init__(self, name: str, delay: str, image: Node | None = None,
                 after: tuple[Node, ...] = ()):
        super().__init__(name, after, image=image)
        self.delay = delay            # the `Delay` whose pair this writes

    def held(self, frame: Frame) -> tuple[int, int]:
        """The size it holds this frame: its input's own, else the frame's."""
        src = self.inputs["image"]
        own = src.own_size(frame) if src is not None else None
        return tuple(own) if own is not None else tuple(frame.root.size)

    def size_for(self, port: str, frame: Frame) -> tuple[int, int]:
        if port == "image":
            return self.held(frame)
        return super().size_for(port, frame)

    def run(self, frame: Frame) -> None:
        r = frame.r
        get = getattr(r, "delay_pair", None)
        src = self.inputs["image"]
        if get is None or src is None:
            return
        # (a delay a reader takes as a stack keeps it whether or
        # not that reader is drawn this frame — the scene off on every output
        # still records, as the look-back did)
        g = frame.graph
        held = g.nodes.get(self.delay) if g is not None else None
        if getattr(held, "read_as_stack", False) and getattr(r, "delay_stack", None) is not None:
            r.delay_stack(self.delay)
        try:
            held = self.held(frame)
            pair = get(self.delay)
            st = frame.state(self.delay, _DELAY_DEFAULT)
            clock = getattr(r, "tempo", None)
            beat = clock.beat() if clock is not None else frame.t * 2.0
            epoch = getattr(clock, "epoch", 0)
            if not delay_due(pair, st, frame.t, beat, epoch):
                pair.kept = True        # between two pictures: it keeps the one it has
                self.said = "holding"
                return
            fbo = pair.target(frame.ctx, held)
            fbo.viewport = (0, 0, *held)
            fbo.use()
            frame.ctx.viewport = (0, 0, *held)
            frame.ctx.clear(0.0, 0.0, 0.0, 0.0)
            at = frame if held == tuple(frame.size) else frame.at(held)
            # (an input that read nothing leaves the pair unwritten — next
            # frame the delay reads nothing and the faces fall back to the
            # pattern)
            if src.reads(at):
                with frame.timed(self.name):
                    src.paint(at, fbo)
                pair.wrote = True
                pair.holds_any = True
            self.said = ""
        except Exception as e:  # noqa: BLE001 — a delay must not take the frame down
            # (nothing written: next frame the delay reads nothing)
            self.said = f"{self.name}: {type(e).__name__}: {e}"[:160]
            rebind = getattr(r, "_rebind", None)
            if rebind is not None:
                rebind(frame.target, frame.vp)


def resize_size(side: int, aspect: str, src: tuple[int, int]) -> tuple[int, int]:
    """A resize's own size: `side` square, or `src`'s
    orientation with its long side `side` and its short side in proportion
    (never under 1 pixel)."""
    side = int(side)
    if aspect == "square":
        return side, side
    w, h = int(src[0]), int(src[1])
    long, short = max(w, h, 1), min(w, h)
    other = max(1, round(side * short / long))
    return (side, other) if w >= h else (other, side)


def _pick(values: tuple, i: Any) -> Any:
    """`values[i]`, held into range (a value off either end is that end's)."""
    try:
        k = int(i)
    except (TypeError, ValueError):
        k = 0
    return values[min(max(k, 0), len(values) - 1)]


# (the values of a resize with none this frame: read, never written)
_RESIZE_DEFAULT = ResizeState()



class ResizeNode(Node):
    """A resize: `resize.1`, `resize.2` …, its `image`
    input's crop (`crop_*`, a normalised rect from the top left) made at a
    size of its own (`size` the long side, `aspect` the input's or square:
    `resize_size`) by `fit` and `filter` (`ViewState.nodes`, read as
    `Frame.state`: values, never a rebuild). So what comes after it — a
    delay's pair (`DelayWrite.held`), an effect's pool (`Effect.own_size`)
    — runs at that size, so no 1080p buffer goes into the faces for no
    reason. It breaks "the consumer decides the size" on purpose.

    Made once a frame (`made`: a half-float target of the renderer's keyed
    `(<name>#own, size)`, so a size step reallocates once each way and the
    size left is kept for `SIZED_KEEP_FRAMES`); a consumer of another size
    gets it fitted by cover (`OWN_FIT`) — painted, or for one that binds a
    texture refitted once a frame into `<name>#fit`, as a delay's is. A
    crop past the input's edge is transparent black (`REFIT_FS`); a linear
    reduction of more than 2× samples mipmaps. It reads what its input
    reads: with nothing, the faces show the pattern, an output its ground."""

    KIND = "resize"
    INPUTS: ClassVar[dict[str, str]] = {"image": IMAGE}
    OUTPUT = IMAGE
    TIMED = True

    def __init__(self, name: str, image: Node | None = None, after: tuple[Node, ...] = ()):
        super().__init__(name, after, image=image)

    def state(self, frame: Frame) -> ResizeState:
        """This frame's values (`Frame.state`), else the defaults."""
        return frame.state(self.name, _RESIZE_DEFAULT)

    def size_for(self, port: str, frame: Frame) -> tuple[int, int]:
        """What `image` is made at: its input's own size, else the frame's."""
        if port == "image":
            src = self.inputs["image"]
            own = src.own_size(frame) if src is not None else None
            return tuple(own) if own is not None else tuple(frame.root.size)
        return super().size_for(port, frame)

    def own_size(self, frame: Frame) -> tuple[int, int] | None:
        st = self.state(frame)
        return resize_size(_pick(RESIZE_SIDES, st.size), _pick(RESIZE_ASPECTS, st.aspect),
                           self.size_for("image", frame))

    def reads(self, frame: Frame) -> bool:
        src = self.inputs["image"]
        return src is not None and src.reads(frame)

    @staticmethod
    def _crop(st: ResizeState) -> tuple[float, float, float, float]:
        """The crop as a GL-uv rect (x0, y0, w, h): `crop_y` runs down."""
        w, h = float(st.crop_w), float(st.crop_h)
        return float(st.crop_x) - w / 2, 1.0 - float(st.crop_y) - h / 2, w, h

    def made(self, frame: Frame) -> moderngl.Texture | None:
        """The picture at its own size, made once a frame (the root's data)
        — None while the input reads nothing."""
        root = frame.root
        key = self.name + "#own"
        if key in root.data:
            return root.data[key]
        root.data[key] = None
        src = self.inputs["image"]
        if src is None or not src.reads(frame):
            return None
        r = frame.r
        st = self.state(frame)
        size = self.size_for("image", frame)
        at_in = root if size == tuple(root.size) else root.at(size)
        own = self.own_size(frame)
        # (the input drawn on demand first, outside the timer: its nodes
        # time themselves, and `resize`'s line is its own refit alone)
        tex = src.image(at_in)
        if tex is None:
            tex = picture(at_in, src, dtype="f2")
        if tex is None:
            return None
        crop = self._crop(st)
        filt = _pick(RESIZE_FILTERS, st.filter)
        fit = _pick(range(len(RESIZE_FITS)), st.fit)
        mip = filt == "linear" and (crop[2] * tex.size[0] / own[0] > 2.0
                                    or crop[3] * tex.size[1] / own[1] > 2.0)
        out, fbo = r._frame_target((key, own), own, dtype="f2")
        fbo.viewport = (0, 0, *own)
        with frame.timed(self.name):
            r._refit(tex, fbo, crop=crop, fit=fit, filter=filt, mip=mip)
        root.data[key] = out
        return out

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        """Its picture laid into `dst` by cover with its filter — or the
        ground while it reads nothing, so a consumer never shows what `dst`
        held."""
        tex = self.made(frame)
        if tex is not None:
            frame.r._refit(tex, dst, fit=OWN_FIT,
                           filter=_pick(RESIZE_FILTERS, self.state(frame).filter))
            return
        rect = tuple(dst.viewport)
        dst.use()
        frame.ctx.viewport = rect
        frame.ctx.clear(0.0, 0.0, 0.0, frame.bg_alpha, viewport=rect)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        """Its picture at the frame's size (the `IMAGE` contract): the one it
        made when that is its own, else refitted once a frame (`#fit`)."""
        tex = self.made(frame)
        if tex is None or tuple(tex.size) == tuple(frame.size):
            return tex
        key = self.name + "#fit"
        if key not in frame.data:
            out, fbo = frame.r._frame_target(frame.key(key), frame.size, dtype="f2")
            fbo.viewport = (0, 0, *frame.size)
            frame.r._refit(tex, fbo, fit=OWN_FIT,
                           filter=_pick(RESIZE_FILTERS, self.state(frame).filter))
            frame.data[key] = out
        return frame.data[key]

    def run(self, frame: Frame) -> None:
        """What it says (GRAPH's summary, Global Constraints' words)."""
        if not self.reads(frame):
            self.said = "its input reads nothing"
            return
        st = self.state(frame)
        w, h = self.own_size(frame)
        said = f"{w}×{h} · {_pick(RESIZE_FITS, st.fit)} · {_pick(RESIZE_FILTERS, st.filter)}"
        cw, ch = float(st.crop_w), float(st.crop_h)
        if cw < 1.0 or ch < 1.0:
            said += f" · crop {cw:.0%}×{ch:.0%}"
        self.said = said


# ---------------------------------------------------------------- the masks

# (the values of a matte with none this frame: read, never written)
_MATTE_DEFAULT = MatteState()


class MatteNode(Node):
    """A matte: `matte.1`, `matte.2` …, its `image` input
    made a mask — a one-channel 8-bit texture at the input's own size (its
    own size, else the frame's): from the picture's brightness, its own
    coverage (how a cut picture becomes a mask again) or its closeness to a
    keyed hue (`matte.<n>.from`), passing at `key`, a `soft` edge about it,
    `invert`, and a `feather` blur (two separable passes inside the node,
    only when > 0) — `ViewState.nodes`, read as `Frame.state`: values,
    never a rebuild. The passes are the renderer's (`masks.MaskPasses`,
    `Renderer.mask_passes`).

    Made once a frame on the first ask (`made`, the root's data), into a
    frame target keyed `(<name>#mask, size)`; a mask consumer
    (`lookback.cover`) binds it as it is, a picture consumer gets it through
    the promotion (`MaskPicture`, the build's). While its input reads
    nothing it makes no mask; fed by nothing it is not built and says so."""

    KIND = "matte"
    INPUTS: ClassVar[dict[str, str]] = {"image": IMAGE}
    OUTPUT = MASK
    TIMED = True
    MADE = "#mask"            # where this frame's mask is kept (`mask_made`)
    refused = ""              # why it makes no mask, in words (`graphview.mask_words`)

    def __init__(self, name: str, image: Node | None = None, after: tuple[Node, ...] = ()):
        super().__init__(name, after, image=image)

    def state(self, frame: Frame) -> MatteState:
        """This frame's values (`Frame.state`), else the defaults."""
        return frame.state(self.name, _MATTE_DEFAULT)

    def size_for(self, port: str, frame: Frame) -> tuple[int, int]:
        """What `image` is made at: its input's own size, else the frame's."""
        if port == "image":
            src = self.inputs["image"]
            own = src.own_size(frame) if src is not None else None
            return tuple(own) if own is not None else tuple(frame.root.size)
        return super().size_for(port, frame)

    def own_size(self, frame: Frame) -> tuple[int, int] | None:
        """Its input's own size, passed
        through as an effect's is — None when the input has none (the mask
        is then at the frame's size). A mask port is handed it refitted to
        the frame (`image`), a picture port promoted (`MaskPicture`)."""
        src = self.inputs["image"]
        return src.own_size(frame) if src is not None else None

    def reads(self, frame: Frame) -> bool:
        src = self.inputs["image"]
        return src is not None and src.reads(frame)

    def made(self, frame: Frame) -> moderngl.Texture | None:
        """The mask, made once a frame (the root's data) at its input's
        size (`size_for`) — None while the input reads nothing."""
        root = frame.root
        key = self.name + "#mask"
        if key in root.data:
            return root.data[key]
        root.data[key] = None
        src = self.inputs["image"]
        if src is None or not src.reads(frame):
            return None
        size = self.size_for("image", frame)
        at_in = root if size == tuple(root.size) else root.at(size)
        # (the input drawn on demand first, outside the timer: its nodes
        # time themselves, and the matte's line is its own passes alone)
        tex = src.image(at_in)
        if tex is None:
            tex = picture(at_in, src)
        if tex is None:
            return None
        st = self.state(frame)
        with frame.timed(self.name):
            out = frame.r.mask_passes().matte(
                tex, key, size, source=_pick(range(len(MATTE_FROM)), st.source),
                level=float(st.key), soft=float(st.soft), invert=bool(st.invert),
                feather=float(st.feather), hue=float(st.hue), sat=float(st.sat),
                ramp=_pick(range(len(KEY_RAMPS)), getattr(st, "ramp", 0)))
        root.data[key] = out
        return out

    def native(self, frame: Frame) -> moderngl.Texture | None:
        """The mask at its own size, as made: what the promotion (and the
        cut) fits by cover themselves."""
        return self.made(frame)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        """Its mask as a mask port binds it (the `MASK` contract: one
        channel at the frame's size — `lookback.cover` fetches it 1:1 by
        the frame's pixel): the mask itself when it is that size, else
        refitted by cover once a frame into `<name>#fit` (one R8 pass,
        `MaskPasses.fit`), so it lands where its promoted picture shows it."""
        return mask_port(self, frame)

    def run(self, frame: Frame) -> None:
        """What it says (GRAPH's summary)."""
        if not self.reads(frame):
            self.said = self.refused = "its input reads nothing: no mask"
            return
        self.refused = ""
        st = self.state(frame)
        w, h = self.size_for("image", frame)
        said = f"{w}×{h} mask · {_pick(MATTE_FROM, st.source)} at {float(st.key):.2f}"
        if float(st.soft) > 0.0:
            said += f" ± {float(st.soft):.2f}"
        if st.invert:
            said += " · inverted"
        feather = min(max(float(st.feather), 0.0), MATTE_FEATHER)
        if feather > 0.0:
            said += f" · feather {feather:g} px"
        self.said = said


class MaskPicture(Node):
    """A mask read as a picture: what a mask
    wired into a picture port is to that port — white (premultiplied,
    opaque) where it passes, black elsewhere, at the consumer's size, the
    mask fitted by cover as an own-sized node's picture is
    (`masks.PROMOTE_FS`). The build makes one per mask node a picture port
    reads (`_Build._taken`), named `<mask>(picture)`: the drawn wire is the
    mask's, the promotion only how the port reads it — no node on GRAPH,
    no edge of its own. One way only: a picture into a mask port is refused
    (`PICTURE_INTO_MASK`). While the mask reads nothing it paints the
    ground, as a resize reading nothing does."""

    KIND = "mask→picture"
    INPUTS: ClassVar[dict[str, str]] = {"mask": MASK}
    OUTPUT = IMAGE
    TIMED = False             # (one cheap pass; the mask's maker times its own)

    def __init__(self, name: str, mask: Node | None = None, after: tuple[Node, ...] = ()):
        super().__init__(name, after, mask=mask)

    def reads(self, frame: Frame) -> bool:
        m = self.inputs["mask"]
        return m is not None and m.reads(frame)

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        m = self.inputs["mask"]
        # (the mask at its own size where its maker keeps one — `native` —
        # fitted by cover here, once, never refitted twice; read
        # upside down when its rows are top first — `mask_of`'s flag)
        tex, flip = mask_of(m, frame) if m is not None else (None, False)
        if tex is not None:
            frame.r.mask_passes().promote(tex, dst, flip=flip)
            return
        rect = tuple(dst.viewport)
        dst.use()
        frame.ctx.viewport = rect
        frame.ctx.clear(0.0, 0.0, 0.0, frame.bg_alpha, viewport=rect)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        """The picture at the frame's size, painted once a frame (`#picture`)."""
        key = self.name + "#picture"
        if key not in frame.data:
            tex, fbo = frame.r._frame_target(frame.key(key), frame.size)
            fbo.viewport = (0, 0, *frame.size)
            self.paint(frame, fbo)
            frame.data[key] = tex
        return frame.data[key]


def mask_of(node: Node, frame: Frame) -> tuple[moderngl.Texture | None, bool]:
    """Mask node `node`'s mask as a pass that fits it by cover reads it:
    its mask at its own size where its maker keeps one
    (`native`: a matte's), else what a mask port binds (`image`); and
    whether its rows are top first — the flip flag. A mask a GL pass made
    has its first row at the bottom, as every texture here; one uploaded
    from a CPU array as it is (the segment worker's) has its top row
    first, and its maker says so by a method `rows_top_first(frame) -> bool`
    (none: False). `masks.MaskPasses.cut(flip=…)` reads such a mask upside
    down, so it lands the right way up."""
    native = getattr(node, "native", None)
    tex = native(frame) if native is not None else node.image(frame)
    return (None, False) if tex is None else (tex, mask_flip(node, frame))


def mask_flip(node: Node, frame: Frame) -> bool:
    """Are mask node `node`'s rows top first (`mask_of`)?"""
    top = getattr(node, "rows_top_first", None)
    return bool(top(frame)) if top is not None else False


def mask_made(node: Node, frame: Frame) -> moderngl.Texture | None:
    """The mask this frame has already made for node `node`, at its own size,
    or None. It never makes one: no pass runs, nothing is drawn (`mask_of`
    makes it). What a thumbnail reads."""
    made = getattr(node, "MADE", None)
    return frame.root.data.get(node.name + made) if made is not None else None


def mask_port(node: Node, frame: Frame) -> moderngl.Texture | None:
    """Mask node `node`'s mask as a mask port binds it (the `MASK`
    contract: one channel at the frame's size, its first row at the bottom
    — `lookback.cover` fetches it 1:1 by the frame's pixel): its own mask
    (`mask_of`) when that is the frame's size and the right way up, else
    refitted by cover — and turned, when its rows are top first —
    once a frame into `<name>#fit` (one R8 pass, `MaskPasses.fit`)."""
    tex, flip = mask_of(node, frame)
    if tex is None or (tuple(tex.size) == tuple(frame.size) and not flip):
        return tex
    key = node.name + "#fit"
    if key not in frame.data:
        frame.data[key] = frame.r.mask_passes().fit(tex, frame.key(key), frame.size, flip=flip)
    return frame.data[key]


# ---------------------------------------------------------------- the hand mask
#
# The polygon a hands node's fingertips make on screen, as a mask: each hand's
# thumb tip and index tip (`ghost.HandPose.joints`, digit then joint, base to
# tip) through the camera wired into its `camera` — none, the hands layer's
# (the reference eye, `ghost.Settled.layer`), else that camera node's
# (`ghost.Settled.through`) — to the frame's pixels, the four filled as one
# closed polygon
# (`masks.MaskPasses.polygon`). Both hands are needed: one alone makes no
# polygon, and the mask passes nothing.

# (digit, joint) of each fingertip the polygon is made of, per hand: the
# thumb's tip and the index finger's (`HandPose.joints` is (5, 5, 3))
HANDMASK_TIPS = ((0, 4), (1, 4))
HANDMASK_SIDES = ("left", "right")
HANDMASK_ONE_HAND = "one hand: both are needed for a polygon — no mask passes"
HANDMASK_NO_HANDS = "no hands seen — no mask passes"
HANDMASK_UNWIRED = "no hands wired into its hands — no mask passes"
HANDMASK_BEHIND = "a fingertip behind the eye — no mask passes"


def hand_polygon(now: Any, camera: CameraState | None, size: tuple[int, int]
                 ) -> tuple[np.ndarray | None, float, str]:
    """The hand mask's polygon from a frame's settled hands `now` (a
    `ghost.Settled`, or None): ``(points, strength, why)`` — `points` the
    fingertips (`HANDMASK_TIPS` of the left hand, then the right's) as
    (k, 2) pixels of a frame `size`, first row at the bottom (GL's), in order
    round their centre so the polygon never crosses itself; `strength` the
    fainter hand's fade (the mask fades as the hands do); `why` empty, or
    why there is no polygon (`points` None). `camera` is the camera the
    tips are seen through: None the hands layer's (`now.layer`, the settled
    camera's when it has none), else a `view.CameraState`
    (`now.through`). A hand with no fingers (a palm-only skeleton) counts as
    none."""
    if now is None:
        return None, 0.0, HANDMASK_NO_HANDS
    poses, vp = now[0], now[1]
    if camera is None:
        layer = getattr(now, "layer", None)
        if layer is not None:
            vp = layer[0]
    elif hasattr(now, "through"):
        vp = now.through(camera)[1]
    seen = {p.side: p for p in poses
            if len(getattr(p, "joints", ())) and float(getattr(p, "fade", 1.0)) > 0.0}
    hands = [seen[k] for k in HANDMASK_SIDES if k in seen]
    if len(hands) < len(HANDMASK_SIDES):
        return None, 0.0, HANDMASK_ONE_HAND if hands else HANDMASK_NO_HANDS
    q = np.array([p.joints[d, j] for p in hands for d, j in HANDMASK_TIPS], dtype=np.float64)
    clip = np.c_[q, np.ones(len(q))] @ np.asarray(vp, dtype=np.float64).T
    if not np.isfinite(clip).all() or (clip[:, 3] <= 1e-6).any():
        return None, 0.0, HANDMASK_BEHIND
    ndc = clip[:, :2] / clip[:, 3:4]
    w, h = max(int(size[0]), 1), max(int(size[1]), 1)
    px = (ndc + 1.0) * 0.5 * np.array([w, h], dtype=np.float64)
    c = px.mean(axis=0)
    px = px[np.argsort(np.arctan2(px[:, 1] - c[1], px[:, 0] - c[0]), kind="stable")]
    strength = min(float(getattr(p, "fade", 1.0)) for p in hands)
    return px, min(max(strength, 0.0), 1.0), ""


# ---------------------------------------------------------------- the body mask
#
# The polygon a fitted body's joints make on screen, as a mask: the body the
# cloud node's device fits to its points (`DeviceRegistry.body`, through the
# renderer's `cloud_source`, duck-typed: `body(role)` → an object with
# `joint(name)` (x, y, z in the cloud's units) and `confidence`), each joint
# of the chosen quad (`BODYMASK_QUADS`) carried as the cloud's first copy on
# screen is drawn — its turn, scale and place — through the view's eye to the
# frame's pixels, and filled as one closed polygon (`masks.MaskPasses.polygon`).

BODYMASK_UNWIRED = "no point cloud wired into its cloud — no mask passes"
BODYMASK_NO_BODY = "no body found in {role}'s points — no mask passes"
BODYMASK_NO_CLOUD = "{cloud} has no points — no mask passes"
BODYMASK_OFF_SCREEN = "{cloud} is drawn nowhere on screen — no mask passes"
BODYMASK_BEHIND = "a joint behind the eye — no mask passes"


def body_polygon(body: Any, quad: int, vp: np.ndarray, turn: np.ndarray, copy,
                 size: tuple[int, int]) -> tuple[np.ndarray | None, float, str]:
    """The body mask's polygon: ``(points, strength, why)`` — `points` the
    joints of quad `quad` (`BODYMASK_QUADS`) of `body` as (k, 2) pixels of a
    frame `size`, first row at the bottom (GL's), in order round their
    centre; `strength` the body's confidence (the mask fades as the fit
    does); `why` empty, or why there is none. Each joint goes through the
    cloud's copy `copy` (`(cx, cy, scale, alpha)`) turned by `turn`, then the
    eye's view-projection `vp`."""
    _, names = BODYMASK_QUADS[_pick(range(len(BODYMASK_QUADS)), quad)]
    q = np.array([body.joint(n) for n in names], dtype=np.float64)
    cx, cy, k = float(copy[0]), float(copy[1]), float(copy[2])
    world = (q @ turn.T) * k + np.array([cx, cy, 0.0])
    clip = np.c_[world, np.ones(len(world))] @ np.asarray(vp, dtype=np.float64).T
    if not np.isfinite(clip).all() or (clip[:, 3] <= 1e-6).any():
        return None, 0.0, BODYMASK_BEHIND
    ndc = clip[:, :2] / clip[:, 3:4]
    w, h = max(int(size[0]), 1), max(int(size[1]), 1)
    px = (ndc + 1.0) * 0.5 * np.array([w, h], dtype=np.float64)
    c = px.mean(axis=0)
    px = px[np.argsort(np.arctan2(px[:, 1] - c[1], px[:, 0] - c[0]), kind="stable")]
    strength = float(getattr(body, "confidence", 1.0)) * float(copy[3])
    return px, min(max(strength, 0.0), 1.0), ""


# (the values of a body mask with none this frame: read, never written)
_BODYMASK_DEFAULT = BodyMaskState()


class BodyMaskNode(Node):
    """A body mask: `bodymask.1`, `bodymask.2` …, the closed polygon four (or
    five) joints of the body fitted to its cloud make on screen
    (`body_polygon`), as a one-channel mask at the frame's size — passing
    inside, `grow` px pushed out (negative: in), its edge `feather` px wide,
    `invert`; which joints, `quad`: `ViewState.nodes`, read as
    `Frame.state`, values, never a rebuild. The mask fades with the fit's
    confidence. The body is the one fitted to the point cloud wired into
    its `cloud` port, carried as that cloud is drawn — its pose, scale and
    first copy — so the cloud's pose and the mask agree. Asking for it is
    what makes the cloud's device fit a body at all.

    Made once a frame on the first ask, as a hand mask's: with no polygon —
    nothing wired, no body found, the cloud off screen — it is still made,
    passing nothing (everything, inverted)."""

    KIND = "bodymask"
    INPUTS: ClassVar[dict[str, str]] = {"cloud": GEOMETRY}
    OUTPUT = MASK
    TIMED = True
    MADE = "#mask"
    refused = ""

    def __init__(self, name: str, cloud: Node | None = None, after: tuple[Node, ...] = ()):
        super().__init__(name, after, cloud=cloud)

    def state(self, frame: Frame) -> BodyMaskState:
        """This frame's values (`Frame.state`), else the defaults."""
        return frame.state(self.name, _BODYMASK_DEFAULT)

    def reads(self, frame: Frame) -> bool:
        return True               # (a mask is made every frame: nothing, with no body)

    def body(self, frame: Frame):
        """The body fitted to the wired cloud's device, asked for this frame
        (`DeviceRegistry.body`), or None."""
        cloud = self.inputs["cloud"]
        role = getattr(cloud, "role", "")
        src = getattr(frame.r, "cloud_source", None)
        ask = getattr(src, "body", None)
        if not role or ask is None:
            return None
        try:
            return ask(role)
        except Exception:  # noqa: BLE001 — a source that raises is a body not there
            return None

    def polygon(self, frame: Frame) -> tuple[np.ndarray | None, float, str]:
        """This frame's polygon (`body_polygon`) at the frame's size."""
        root = frame.root
        cloud = self.inputs["cloud"]
        if not isinstance(cloud, PointCloud):
            return None, 0.0, BODYMASK_UNWIRED
        body = self.body(frame)
        if body is None:
            return None, 0.0, BODYMASK_NO_BODY.format(role=cloud.role or "its device")
        pts = cloud.cloud(frame)
        if pts is None or not getattr(pts, "n", 0):
            return None, 0.0, BODYMASK_NO_CLOUD.format(cloud=cloud.name)
        try:   # DEBT: bodymask-first-eye-first-copy
            vp, turn, inst = cloud.placement(frame, np.asarray(pts.bounds, np.float64))
        except Exception:  # noqa: BLE001 — a renderer without a field: the cloud as it is
            vp, turn = eye_of_frame(frame, cloud), turn_matrix(0.0, 0.0)
            inst = [(0.0, 0.0, 1.0, 1.0)]
        if not len(inst):
            return None, 0.0, BODYMASK_OFF_SCREEN.format(cloud=cloud.name)
        return body_polygon(body, self.state(frame).quad, vp, turn, inst[0], root.size)

    def made(self, frame: Frame) -> moderngl.Texture | None:
        """The mask, made once a frame (the root's data) at the frame's size."""
        root = frame.root
        key = self.name + "#mask"
        if key in root.data:
            return root.data[key]
        st = self.state(frame)
        pts, strength, _ = self.polygon(frame)
        with frame.timed(self.name):
            out = frame.r.mask_passes().polygon(
                pts if pts is not None else (), key, root.size,
                grow=min(max(float(st.grow), -BODYMASK_GROW), BODYMASK_GROW),
                feather=min(max(float(st.feather), 0.0), BODYMASK_FEATHER),
                strength=strength, invert=bool(st.invert))
        root.data[key] = out
        return out

    def native(self, frame: Frame) -> moderngl.Texture | None:
        """The mask as made, at the frame's size."""
        return self.made(frame)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        """Its mask as a mask port binds it (`mask_port`)."""
        return mask_port(self, frame)

    def run(self, frame: Frame) -> None:
        """What it says (GRAPH's summary)."""
        pts, strength, why = self.polygon(frame)
        st = self.state(frame)
        self.refused = why
        if pts is None:
            self.said = why
            return
        said = f"{_pick(BODYMASK_QUADS, st.quad)[0]} · {len(pts)}-sided polygon"
        if float(st.grow):
            said += f" · grow {float(st.grow):+g} px"
        if float(st.feather) > 0.0:
            said += f" · feather {float(st.feather):g} px"
        if strength < 1.0:
            said += f" · {strength:.0%}"
        if st.invert:
            said += " · inverted"
        self.said = said


# (the values of a hand mask with none this frame: read, never written)
_HANDMASK_DEFAULT = HandMaskState()


class HandMaskNode(Node):
    """A hand mask: `handmask.1`, `handmask.2` …, the closed polygon its hands
    node's thumbs and index fingers make on screen (`hand_polygon`), as a
    one-channel mask at the frame's size — passing inside, `grow` px pushed
    out (negative: in), its edge `feather` px wide, `invert`
    (`ViewState.nodes`, read as `Frame.state`, values, never a rebuild),
    seen through the camera node wired into its `camera` (`camera`; none
    wired: the hands layer's camera). The mask fades with the
    fainter hand. The hands are the wire into its `hands` port, a hands
    node: they need not be drawn anywhere else for the mask to follow them.

    Made once a frame on the first ask (`made`, the root's data, into a frame
    target keyed `(<name>#mask, size)`), like a matte's: a mask port binds it
    (`mask_port`), a picture port reads it promoted (`MaskPicture`). With no
    polygon this frame — one hand or none, nothing wired in — it is still
    made, passing nothing (everything, inverted), so a cut by it cuts its
    picture away rather than showing it whole."""

    KIND = "handmask"
    INPUTS: ClassVar[dict[str, str]] = {"hands": GEOMETRY}
    OUTPUT = MASK
    TIMED = True
    MADE = "#mask"            # where this frame's mask is kept (`mask_made`)
    refused = ""              # why it passes nothing, in words (`graphview.mask_words`)

    def __init__(self, name: str, hands: Node | None = None, after: tuple[Node, ...] = (),
                 camera: str | None = None):
        super().__init__(name, after, hands=hands)
        # the camera node wired into its `camera` (None: the hands layer's)
        self.camera = camera

    def state(self, frame: Frame) -> HandMaskState:
        """This frame's values (`Frame.state`), else the defaults."""
        return frame.state(self.name, _HANDMASK_DEFAULT)

    def reads(self, frame: Frame) -> bool:
        return True               # (a mask is made every frame: nothing, with no hands)

    def polygon(self, frame: Frame) -> tuple[np.ndarray | None, float, str]:
        """This frame's polygon (`hand_polygon`) at the frame's size."""
        root = frame.root
        hands = self.inputs["hands"]
        if hands is None:
            return None, 0.0, HANDMASK_UNWIRED
        now = hands.now(root) if hasattr(hands, "now") else None
        cam = frame.camera_of(self.camera) if self.camera is not None else None
        return hand_polygon(now, cam, root.size)

    def made(self, frame: Frame) -> moderngl.Texture | None:
        """The mask, made once a frame (the root's data) at the frame's size."""
        root = frame.root
        key = self.name + "#mask"
        if key in root.data:
            return root.data[key]
        st = self.state(frame)
        pts, strength, _ = self.polygon(frame)
        with frame.timed(self.name):
            out = frame.r.mask_passes().polygon(
                pts if pts is not None else (), key, root.size,
                grow=min(max(float(st.grow), -HANDMASK_GROW), HANDMASK_GROW),
                feather=min(max(float(st.feather), 0.0), HANDMASK_FEATHER),
                strength=strength, invert=bool(st.invert))
        root.data[key] = out
        return out

    def native(self, frame: Frame) -> moderngl.Texture | None:
        """The mask as made, at the frame's size."""
        return self.made(frame)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        """Its mask as a mask port binds it (`mask_port`)."""
        return mask_port(self, frame)

    def run(self, frame: Frame) -> None:
        """What it says (GRAPH's summary)."""
        pts, strength, why = self.polygon(frame)
        st = self.state(frame)
        self.refused = why
        if pts is None:
            self.said = why
            return
        said = f"{len(pts)}-sided polygon · {self.camera or 'layer'}'s eye"
        if float(st.grow):
            said += f" · grow {float(st.grow):+g} px"
        if float(st.feather) > 0.0:
            said += f" · feather {float(st.feather):g} px"
        if strength < 1.0:
            said += f" · {strength:.0%}"
        if st.invert:
            said += " · inverted"
        self.said = said


# (the values of a cut with none this frame: read, never written)
_CUT_DEFAULT = CutState()


class CutNode(Node):
    """A cut: `cut.1`, `cut.2` …, its
    `image` cut by the mask on its `mask` port — where the mask passes the
    picture, elsewhere cut away to transparent black (premultiplied, so
    colour and alpha go together): on a `composite.<n>.over` what is under
    shows through, on an output the ground. `cut.<n>.amount` how far (1 to
    nothing, 0.5 the cut part dimmed by half), `cut.<n>.invert` keeps the hole
    and cuts the rest (`ViewState.nodes`, read as `Frame.state`: values,
    never a rebuild). The one pass is the renderer's (`masks.MaskPasses.cut`,
    `CUT_FS`); the mask is sampled bilinearly at the picture's size, fitted
    by cover as its promoted picture is (`mask_of`: the maker's own-size
    mask, and the flip flag for a mask whose rows are top first).

    Its own size is its picture's (an own-sized input's: the cut made
    there, then fitted into a consumer of another size by cover, as an
    effect's is). No mask wired — or a mask making nothing this frame (a
    matte reading nothing) — and it is its picture through, untouched: no
    pass, no texture of its own (`image`, `paint` the input's). Made once a
    frame on the first ask (`made`, into a frame target `<name>#cut`), so
    a consumer never reads what it writes. Fed nothing on `image`, it is
    not built and says so."""

    KIND = "cut"
    INPUTS: ClassVar[dict[str, str]] = {"image": IMAGE, "mask": MASK}
    OUTPUT = IMAGE
    TIMED = True

    def __init__(self, name: str, image: Node | None = None, mask: Node | None = None,
                 after: tuple[Node, ...] = ()):
        super().__init__(name, after, image=image, mask=mask)

    def state(self, frame: Frame) -> CutState:
        """This frame's values (`Frame.state`), else the defaults."""
        return frame.state(self.name, _CUT_DEFAULT)

    def own_size(self, frame: Frame) -> tuple[int, int] | None:
        """Its picture's: passed through as
        an effect's is — None when its input has none."""
        src = self.inputs["image"]
        return src.own_size(frame) if src is not None else None

    def reads(self, frame: Frame) -> bool:
        src = self.inputs["image"]
        return src is not None and src.reads(frame)

    def mask(self, frame: Frame) -> tuple[moderngl.Texture | None, bool]:
        """The mask it cuts by this frame and its flip flag (`mask_of`) —
        (None, False) with none wired, or one reading or making nothing."""
        m = self.inputs["mask"]
        if m is None or not m.reads(frame):
            return None, False
        return mask_of(m, frame)

    def cuts(self, frame: Frame) -> bool:
        """Whether it cuts this frame: its picture reads and its mask makes
        one. Else it is its picture through, untouched."""
        return self.reads(frame) and self.mask(frame)[0] is not None

    def made(self, frame: Frame) -> moderngl.Texture | None:
        """The cut picture at `frame`'s size, made once a frame (`frame`'s
        data — an own-sized one's at its size, `Frame.at`) into an RGBA8
        frame target `<name>#cut` — None when it does not cut."""
        key = self.name + "#cut"
        if key in frame.data:
            return frame.data[key]
        frame.data[key] = None
        if not self.cuts(frame):
            return None
        src = self.inputs["image"]
        # (the picture and the mask made on demand first, outside the timer:
        # their nodes time themselves, and the cut's line is its pass alone)
        tex = src.image(frame)
        if tex is None:
            tex = picture(frame, src)
        mask, flip = self.mask(frame)
        if tex is None or mask is None:
            return None
        st = self.state(frame)
        out, fbo = frame.r._frame_target(frame.key(key), frame.size)
        fbo.viewport = (0, 0, *frame.size)
        with frame.timed(self.name):
            frame.r.mask_passes().cut(tex, mask, fbo, invert=bool(st.invert),
                                      amount=min(max(float(st.amount), 0.0), 1.0), flip=flip)
        frame.data[key] = out
        return out

    def _own(self, frame: Frame) -> tuple[int, int] | None:
        """Its own size when that is not `frame`'s, else None."""
        own = self.own_size(frame)
        return tuple(own) if own is not None and tuple(own) != tuple(frame.size) else None

    def _at_own(self, frame: Frame, own: tuple[int, int]) -> moderngl.Texture | None:
        root = frame.root
        return self.made(root if own == tuple(root.size) else root.at(own))

    def image(self, frame: Frame) -> moderngl.Texture | None:
        """Its picture at the frame's size (the `IMAGE` contract): the
        input's own while it does not cut; else the cut made here, or made
        at its own size and refitted once a frame (`#fit`, half-float)."""
        src = self.inputs["image"]
        if not self.cuts(frame):
            return src.image(frame) if src is not None else None
        own = self._own(frame)
        if own is None:
            return self.made(frame)
        key = self.name + "#fit"
        if key not in frame.data:
            tex = self._at_own(frame, own)
            out, fbo = frame.r._frame_target(frame.key(key), frame.size, dtype="f2")
            fbo.viewport = (0, 0, *frame.size)
            if tex is not None:
                frame.r._refit(tex, fbo, fit=OWN_FIT)
            else:
                fbo.use()
                frame.ctx.viewport = (0, 0, *frame.size)
                frame.ctx.clear(0.0, 0.0, 0.0, 0.0)
            frame.data[key] = out
        return frame.data[key]

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        """Its picture into `dst`: the input painted as it is while it does
        not cut; else the cut 1:1, or laid in by cover from its own size."""
        src = self.inputs["image"]
        if src is None:
            return
        if not self.cuts(frame):
            src.paint(frame, dst)
            return
        own = self._own(frame)
        if own is not None:
            tex = self._at_own(frame, own)
            if tex is not None:
                frame.r._refit(tex, dst, fit=OWN_FIT)
                return
        super().paint(frame, dst)

    def run(self, frame: Frame) -> None:
        """What it says (GRAPH's summary)."""
        m = self.inputs["mask"]
        if not self.reads(frame):
            self.said = "its picture reads nothing"
        elif m is None:
            self.said = "no mask wired: its picture through, whole"
        elif not m.reads(frame):
            self.said = f"{m.name} makes nothing: its picture through, whole"
        else:
            st = self.state(frame)
            said = f"cut by {m.name}"
            if st.invert:
                said += " · inverted"
            amount = min(max(float(st.amount), 0.0), 1.0)
            if amount < 1.0:
                said += f" · amount {amount:.2f}"
            self.said = said
            # (made here, in order, where it is read at the
            # frame's size — as an effect folds in its `run` — never pulled
            # half-way through another node's pass: its mask pass binds its
            # own target and texture units, and a cut of the faces' cover
            # inside an effect's pass drew that effect black)
            if self._own(frame) is None and (frame.graph is None
                                             or frame.graph.at_frame(self)):
                self.made(frame)


# (the values of a segment with none this frame: read, never written)
_SEGMENT_DEFAULT = SegmentState()


class SegmentNode(Node):
    """A segment: `segment.1`,
    `segment.2` …, its `image` cut into a foreground and a background by a
    matte. The node itself is the matte (`OUTPUT` a mask: the `segment.<n>.mask`
    pin); its pictures are two pin nodes over it (`SegmentPin`:
    `segment.<n>.fg`, the input where the matte passes, cut away elsewhere;
    `segment.<n>.bg`, the reverse). `ViewState.nodes`, read as
    `Frame.state`, holds its values (never a rebuild).

    `segment.<n>.mode`:
    - **person** — a model's matte, made off the frame thread by the
      renderer's worker for this node (`Renderer.segmenter(name)`, a
      `segment.SegmentWorker`, reached duck-typed: graph.py never imports
      segment.py). Once a frame the newest result is pulled into the node's
      mask texture (uploaded only when its index moved; `segment.<n>.smooth`
      keeps that much of the last one), then the input is submitted — the
      channel's own CPU frame when the wire comes straight from a channel
      whose newest frame has pixels and is fitted by cover (the shortcut: no
      readback; it changes where the worker reads, never what is wired),
      else the picture downsampled and read back once (`MaskPasses.
      readback`, the dream's path) — and only when the input moved (a
      channel's frame id; any other picture every frame), and only while
      the worker has nothing waiting. The matte is the worker's array as
      it is, rows top first: `rows_top_first` says so and every pass that
      samples it turns it (`mask_of`).
    - **motion** — no worker: a background model in GLSL on the frame
      thread (`masks.MaskPasses.motion` / `learn` over the renderer's
      half-float pair for this node, `Renderer.motion_pair`): the matte
      passes where the picture differs from the background past
      `segment.<n>.sense`, and the background learns the picture at a rate
      that fades a still thing in over `segment.<n>.learn` seconds.
    - **subject** — declared in the choice, refused in words.
      # DEBT: segment-subject-mode

    `segment.<n>.feather` blurs the matte (`MaskPasses.feather`). Before the
    first matte, with `segment.<n>.on` off, with no worker (a renderer given no
    `segment_cfg`), on a worker's error, or with an
    input reading nothing, it makes no matte: `fg` is the input whole,
    `bg` nothing, `mask` nothing — and off, the worker is not fed (it
    sleeps). Fed nothing on `image`, it is not built and says so."""

    KIND = "segment"
    INPUTS: ClassVar[dict[str, str]] = {"image": IMAGE}
    OUTPUT = MASK
    TIMED = True
    MADE = "#matte"           # where this frame's matte is kept (`mask_made`)
    refused = ""              # why it makes no matte, in words (`graphview.mask_words`)

    def __init__(self, name: str, image: Node | None = None, after: tuple[Node, ...] = ()):
        super().__init__(name, after, image=image)
        self._raw = None              # the texture the newest result went into …
        self._uploaded = -1           # … and that result's index
        self._prev: np.ndarray | None = None    # the smoothed matte, for the next
        self._feathered = None        # (raw texture, index, radius, out) last blurred
        self._fed: tuple | None = None          # what was last submitted (moved?)
        self._n = 0                   # the submits' own count
        self._buf: np.ndarray | None = None     # the readback's array
        self._worker = None           # the worker the results came from
        self.taken = {"shortcut": 0, "readback": 0}   # each input path's submits

    def state(self, frame: Frame) -> SegmentState:
        """This frame's values (`Frame.state`), else the defaults."""
        return frame.state(self.name, _SEGMENT_DEFAULT)

    def mode(self, frame: Frame) -> str:
        return _pick(SEGMENT_MODES, self.state(frame).mode)

    def quality(self, frame: Frame) -> str:
        return _pick(SEGMENT_QUALITY, self.state(frame).quality)

    def rows_top_first(self, frame: Frame) -> bool:
        """The flip flag (`mask_of`): a worker's matte is its array as it
        is, top row first; motion's a GL pass's."""
        return self.mode(frame) != "motion"

    # ---- the matte, once a frame ----

    def matte(self, frame: Frame) -> moderngl.Texture | None:
        """This frame's matte at its own size (the root's data: made on the
        first ask, `run` or a consumer), or None when it makes none — with
        the words it says (`said`)."""
        root = frame.root
        key = self.name + "#matte"
        if key not in root.data:
            root.data[key] = None
            tex, said = self._make(root)
            root.data[key] = tex
            self.said = said
            self.refused = said if tex is None else ""
        return root.data[key]

    def _make(self, frame: Frame) -> tuple[moderngl.Texture | None, str]:
        st = self.state(frame)
        mode = self.mode(frame)
        src = self.inputs["image"]
        whole = "its picture through, whole"
        if not st.on:
            return None, f"off: {whole}, the worker idle"
        if mode == "subject":
            return None, (f"subject is not in this build: {whole} (use person or "
                          "motion)")
        if src is None or not src.reads(frame):
            if isinstance(src, MediaNode):
                return None, f"no frame on channel {src.channel}: {whole}"
            return None, f"its picture reads nothing: {whole}"
        if mode == "motion":
            return self._motion(frame, st)
        worker = getattr(frame.r, "segmenter", lambda name: None)(self.name)
        if worker is None:
            return None, f"no worker in the preview: {whole}"
        if worker is not self._worker:
            self._worker, self._uploaded, self._prev, self._fed = worker, -1, None, None
        raw = self._pull(frame, worker, st)
        with frame.timed(self.name):
            self._feed(frame, worker, src)
        if worker.error:
            return None, f"{worker.said()}: {whole}"
        if raw is None:
            return None, f"{worker.said()}: {whole} until the first matte"
        return self._feather(frame, raw, self._uploaded, st), worker.said()

    def _pull(self, frame: Frame, worker, st: SegmentState) -> moderngl.Texture | None:
        """The newest result in the node's mask texture (`<name>#mask`, one
        channel at the result's size, rows top first as the array's):
        written only when its index moved (or the texture is new) —
        smoothed against the last by `segment.<n>.smooth`. None before the first."""
        got = worker.latest()
        if got is None:
            return None
        mask, index, size = got
        size = (int(size[0]), int(size[1]))
        tex, _ = frame.r._frame_target(self.name + "#mask", size, components=1)
        if index != self._uploaded or tex is not self._raw:
            # (the smoothed matte is kept in float: re-quantised each result,
            # a smooth near 1 would stall short of the new value for good —
            # 1 itself would never move, so it is held under)
            k = min(max(float(st.smooth), 0.0), 0.99)
            if index != self._uploaded:
                m = np.asarray(mask, dtype=np.float32)
                if k > 0.0 and self._prev is not None and self._prev.shape == m.shape:
                    m = self._prev * k + m * (1.0 - k)
                self._prev = m
            elif self._prev is None:
                self._prev = np.asarray(mask, dtype=np.float32)
            up = np.ascontiguousarray(np.clip(np.round(self._prev), 0, 255).astype(np.uint8))
            tex.write(up.tobytes(), alignment=1)
            self._raw, self._uploaded = tex, index
        return tex

    def _feather(self, frame: Frame, raw: moderngl.Texture, index: int,
                 st: SegmentState) -> moderngl.Texture:
        """`raw` blurred by `segment.<n>.feather` (`<name>#feather`), blurred
        again only when the matte or the radius moved."""
        radius = min(max(float(st.feather), 0.0), SEGMENT_FEATHER)
        if radius <= 0.0:
            return raw
        key = self.name + "#feather"
        out, _ = frame.r._frame_target(key, tuple(raw.size), components=1)
        got = self._feathered
        if got is not None and got[0] is raw and got[1] == index and got[2] == radius \
                and got[3] is out:
            return out
        out = frame.r.mask_passes().feather(raw, key, radius)
        self._feathered = (raw, index, radius, out)
        return out

    def _feed(self, frame: Frame, worker, src: Node) -> None:
        """Submit the input when it moved and the worker would take it: the
        channel's own pixels by the shortcut, else the readback."""
        quality = self.quality(frame)
        mf = None
        if isinstance(src, MediaNode):
            now = getattr(frame.r, "media_now", None)
            mf, fit = now(src.channel) if now is not None else (None, None)
            if mf is None:
                return
            moved = ("channel", src.channel, mf.frame, quality)
        else:
            moved = None                      # (any other picture moves every frame)
        if moved is not None and moved == self._fed:
            return
        if not worker.wants():
            return
        self._n += 1
        if (mf is not None and mf.pixels is not None and fit == 0
                and src.alpha_of is None):
            # the shortcut: the channel's frame as it is (rows top first),
            # fitted by cover as the picture is, so the matte lands on it
            worker.submit(mf.pixels, self._n, quality)
            self.taken["shortcut"] += 1
        else:
            tex = src.image(frame)
            if tex is None:
                tex = picture(frame, src)
            if tex is None:
                return
            size = worker.input_size(tuple(frame.size), quality)
            self._buf = frame.r.mask_passes().readback(
                tex, frame.key(self.name + "#down"), size, self._buf)
            worker.submit(self._buf[::-1], self._n, quality)    # (rows top first)
            self.taken["readback"] += 1
        self._fed = moved

    def _motion(self, frame: Frame, st: SegmentState) -> tuple[moderngl.Texture | None, str]:
        """Motion mode's matte, on the frame thread: the difference from the
        background model, then the model's step (see the class)."""
        src = self.inputs["image"]
        tex = src.image(frame)
        if tex is None:
            tex = picture(frame, src)
        if tex is None:
            return None, "its picture reads nothing: its picture through, whole"
        size = tuple(frame.size)
        pair = frame.r.motion_pair(self.name)
        bg = pair.read[0] if pair.holds and pair.read is not None else None
        if bg is not None and tuple(bg.size) != size:
            bg = None
        t = float(frame.t)
        last = getattr(pair, "t", None)
        dt = 0.0 if last is None else min(max(t - last, 0.0), 0.25)
        pair.t = t
        learn = min(max(float(st.learn), SEGMENT_LEARN[0]), SEGMENT_LEARN[1])
        k = 1.0 - float(np.exp(-dt / learn))
        passes = frame.r.mask_passes()
        out, fbo = frame.r._frame_target(self.name + "#mask", size, components=1)
        fbo.viewport = (0, 0, *size)
        with frame.timed(self.name):
            passes.motion(tex, bg, fbo, sense=min(max(float(st.sense), 0.0), 1.0))
            wfbo = pair.target(frame.ctx, size)
            wfbo.viewport = (0, 0, *size)
            passes.learn(tex, bg, wfbo, k)
            pair.wrote = True
            pair.turn()
        self._raw, self._uploaded = out, -1
        said = (f"{size[0]}×{size[1]} · motion · sense {float(st.sense):.2f} · "
                f"learns in {learn:g} s")
        return self._feather(frame, out, int(t * 1000), st), said

    # ---- the mask contract ----

    def reads(self, frame: Frame) -> bool:
        return self.matte(frame) is not None

    # (no `own_size`: the matte is at the model's size — `native` — and every
    # consumer of a mask fits it by cover from there, as a matte's)

    def native(self, frame: Frame) -> moderngl.Texture | None:
        """The matte at its own size, as made (rows as `rows_top_first`
        says): what the promotion, a cut and the pins fit by cover."""
        return self.matte(frame)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        """The matte as a mask port binds it (`mask_port`)."""
        return mask_port(self, frame)

    def run(self, frame: Frame) -> None:
        """The matte made (and the worker fed) once a frame, and what it says."""
        self.matte(frame)


class SegmentPin(Node):
    """A segment's picture: `segment.<n>.fg` — its input
    where the matte passes, cut away elsewhere (premultiplied: on a
    `composite.<n>.over` what is under shows through) — or `segment.<n>.bg`, the
    input where the matte does not pass. One `masks.MaskPasses.cut` pass
    once a frame into `<name>#cut` at the frame's size, the matte fitted by
    cover (and turned when its rows are top first: `mask_of`), feathered as
    its segment says. While the segment makes no matte: `fg` the input
    whole, `bg` nothing (transparent black; it reads nothing)."""

    KIND = "segment pin"
    INPUTS: ClassVar[dict[str, str]] = {"segment": MASK}
    OUTPUT = IMAGE
    TIMED = False             # (one cut pass; the segment times its own work)

    def __init__(self, name: str, which: str, segment: Node | None = None,
                 after: tuple[Node, ...] = ()):
        if which not in ("fg", "bg"):
            raise ValueError(f"segment pin {name!r}: fg or bg, not {which!r}")
        super().__init__(name, after, segment=segment)
        self.which = which

    def _src(self) -> Node | None:
        seg = self.inputs["segment"]
        return seg.inputs.get("image") if seg is not None else None

    def _cuts(self, frame: Frame) -> bool:
        seg = self.inputs["segment"]
        return seg is not None and seg.reads(frame)

    def reads(self, frame: Frame) -> bool:
        src = self._src()
        if self.which == "bg" and not self._cuts(frame):
            return False
        return src is not None and src.reads(frame)

    def made(self, frame: Frame) -> moderngl.Texture | None:
        """The cut picture at `frame`'s size, once a frame — None while the
        segment makes no matte."""
        key = self.name + "#cut"
        if key in frame.data:
            return frame.data[key]
        frame.data[key] = None
        src = self._src()
        if src is None or not self._cuts(frame):
            return None
        tex = src.image(frame)
        if tex is None:
            tex = picture(frame, src)
        mask, flip = mask_of(self.inputs["segment"], frame)
        if tex is None or mask is None:
            return None
        out, fbo = frame.r._frame_target(frame.key(key), frame.size)
        fbo.viewport = (0, 0, *frame.size)
        frame.r.mask_passes().cut(tex, mask, fbo, invert=self.which == "bg", flip=flip)
        frame.data[key] = out
        return out

    def _nothing(self, frame: Frame) -> moderngl.Texture:
        key = self.name + "#none"
        if key not in frame.data:
            out, fbo = frame.r._frame_target(frame.key(key), frame.size)
            fbo.use()
            frame.ctx.viewport = (0, 0, *frame.size)
            frame.ctx.clear(0.0, 0.0, 0.0, 0.0)
            frame.data[key] = out
        return frame.data[key]

    def image(self, frame: Frame) -> moderngl.Texture | None:
        got = self.made(frame)
        if got is not None:
            return got
        src = self._src()
        if self.which == "fg" and src is not None:
            return src.image(frame)
        return self._nothing(frame)

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        if self.made(frame) is None:
            src = self._src()
            if self.which == "fg" and src is not None:
                src.paint(frame, dst)
                return
            rect = tuple(dst.viewport)
            dst.use()
            frame.ctx.viewport = rect
            frame.ctx.clear(0.0, 0.0, 0.0, 0.0, viewport=rect)
            return
        super().paint(frame, dst)

    def run(self, frame: Frame) -> None:
        seg = self.inputs["segment"]
        what = "foreground" if self.which == "fg" else "background"
        if self._cuts(frame):
            self.said = f"the {what}, cut by {seg.name}'s matte"
        else:
            self.said = (f"{seg.name if seg else 'its segment'} makes no matte: "
                         + ("its picture whole" if self.which == "fg" else "nothing"))


# ---------------------------------------------------------------- layers

class Cover(Node):
    """The faces' coverage mask (`render.CoverTarget`), `scene.cover`: the
    scene's faces again, solid, one channel — made only where a wire takes
    it (a cut's mask). Reads the face
    buffer the scene pass left, so it runs after the scene it masks."""

    KIND = "layer"
    INPUTS: ClassVar[dict[str, str]] = {"scene": IMAGE}
    OUTPUT = MASK
    REFS: ClassVar[frozenset[str]] = frozenset({"scene"})   # the face buffer, not the picture
    # (drawn only where a consumer pulls it — behind a
    # switch's unpicked input its scene is not run, and its mask is not made)
    MAKES = True

    def __init__(self, name: str, after: tuple[Node, ...] = (), of: str = "scene",
                 **inputs: Node | None):
        super().__init__(name, after, **inputs)
        # the scene whose pass it masks, by its name — never read off its
        # input, which is a `KeyNode` while black is clear keys the scene
        self.of_scene = of

    def of(self) -> str:
        """The scene this cover masks (each scene its own)."""
        return getattr(self, "of_scene", "scene")

    def run(self, frame: Frame) -> None:
        # (built only where something reads it — a cut's mask)
        with frame.timed(self.name), _in_pass(frame.r, self.of()):
            got = frame.r._draw_cover(frame.w, frame.h)
        frame.root.data[self.name + "#mask"] = got

    def image(self, frame: Frame) -> moderngl.Texture | None:
        # (the root frame's: a frame at another size, made before the cover
        # was drawn — a resize's, the faces' — reads the one mask too)
        return frame.root.data.get(self.name + "#mask")


class HandsLayer(Node):
    """The hands' layer (`Ghost.layer`): its geometry — the hands, settled
    once a frame by the `Hands` node — drawn alone in the shared camera,
    opaque with depth and their own MSAA, into their own colour and depth
    textures; and the guide and the tethers' labels into a second one
    (`Ghost.readout`) that no effect bends — while the layer reaches a live
    effect (`readout` "downstream", the effects in `downstream`: a
    through output's slots), or always (`readout` "always": the hands
    are also inside the scene, or an effect sits on the layer, so the
    guide may never be in a picture the effects bend). With no
    geometry wired it draws nothing (the hands are the wire
    into its `hands` port, never read by name). A pass that raises is
    caught (`Renderer._hands_failed`): the frame goes on without the
    hands and `Ghost.error` says why.

    The layer is its geometry's `Ghost` (`Hands.ghost`) — a
    second hands node's layer (`hands.2`) is a second Ghost's — and what
    it drew is kept per node (`frame.data`), never in one slot."""

    KIND = "layer"
    INPUTS: ClassVar[dict[str, str]] = {"geometry": GEOMETRY}
    OUTPUT = IMAGE
    MAKES = True

    def __init__(self, name: str, after: tuple[Node, ...] = (), readout: str = "downstream",
                 **inputs: Node | None):
        super().__init__(name, after, **inputs)
        # "always", or "downstream": split while an effect of `downstream`
        # — what reads the layer, followed on (`_Build._split`) — is live
        self.readout = readout
        self.downstream: tuple[str, ...] = ()
        # laid depth-aware by a composite (`_Build.build` marks it)
        self.depth_laid = False

    @property
    def in_world(self) -> bool:
        """Whether this layer is laid depth-aware —
        at an output (`laid` "depth") or by a depth composite — and so drawn
        through the scene's (the loadable patch's) eye, its depth comparable with the
        scene's. Otherwise it is a screen-space picture through the meta controller's
        reference eye, keeping its size whatever the loadable patch's eye."""
        return getattr(self, "laid", "over") == "depth" or getattr(self, "depth_laid", False)

    def split(self, frame: Frame) -> bool:
        """Whether the guide is split out of the layer this frame (once a
        frame): always while the hands are also in the scene or an effect
        sits on the layer — the guide is never in a picture the effects
        bend — else while the layer reaches a live effect (a
        wired frame's slots)."""
        key = self.name + "#split"
        got = frame.data.get(key)
        if got is None:
            if getattr(self, "readout", "downstream") == "always":
                got = True
            else:
                live = frame.r.fx.state.live
                got = any(live(e) for e in getattr(self, "downstream", ()))
            frame.data[key] = got
        return got

    def ghost(self, frame: Frame):
        """The `Ghost` this layer draws: its geometry's; None with nothing
        wired into it."""
        geo = self.inputs["geometry"]
        return geo.ghost(frame) if geo is not None else None

    def drew(self, frame: Frame) -> bool:
        """The layer drew this frame (a hand shows)."""
        return bool(frame.data.get(self.name + "#drew"))

    def run(self, frame: Frame) -> None:
        r = frame.r
        frame.data[self.name + "#drew"] = False
        geo = self.inputs["geometry"]
        if geo is None:
            return                  # no hands wired into it — an empty layer
        split = self.split(frame)
        gh = geo.ghost(frame)
        drew = False
        try:
            with frame.timed(self.name):
                kw = {"lines": True} if getattr(geo, "draw_as", "solid") == "lines" else {}
                drew = gh.layer(frame.size, frame.t, readout=split, now=geo.now(frame),
                                settled=True, world=self.in_world, **kw)
        except Exception as e:  # noqa: BLE001 — the hands must not take the frame down
            r._hands_failed(e, frame.target, frame.vp, ghost=gh)
            drew = False
        frame.data[self.name + "#drew"] = bool(drew)
        frame.hands = frame.hands or bool(drew)
        ro = gh.readout if drew else None
        if ro is not None:
            frame.readout, frame.readout_ghost = ro, gh
        frame.stats["layer"] = bool(frame.stats.get("layer")) or bool(drew)
        frame.stats["readout"] = bool(frame.stats.get("readout")) or ro is not None

    def image(self, frame: Frame) -> moderngl.Texture | None:
        gh = self.ghost(frame)
        return gh.tex if gh is not None and self.drew(frame) else None

    def depth(self, frame: Frame) -> moderngl.Texture | None:
        gh = self.ghost(frame)
        return gh.depth if gh is not None and self.drew(frame) else None

    def readout_image(self, frame: Frame) -> moderngl.Texture | None:
        """The guide and the tethers' labels this layer split out, or None."""
        gh = self.ghost(frame)
        return gh.readout if gh is not None and self.drew(frame) else None

    def alpha(self, frame: Frame) -> float:
        gh = self.ghost(frame)
        return float(gh.state.alpha) if gh is not None else 1.0

    def lay(self, frame: Frame, dst: moderngl.Framebuffer, rect: tuple, blend: str,
            opaque: bool, flip: tuple[bool, bool] = (False, False),
            scene_depth: moderngl.Texture | None = None) -> None:
        """Plain over is `Ghost.composite`'s blend; add
        and depth-aware are `Renderer.lay`'s."""
        if blend == "over" or (blend == "depth" and scene_depth is None):
            gh = self.ghost(frame)
            if gh is not None:
                gh.composite(dst, rect, opaque=opaque, flip=flip)
            return
        super().lay(frame, dst, rect, blend, opaque, flip, scene_depth)


class Readout(Node):
    """The readout alone: the guide and the tethers' labels
    of the hands its geometry settled, into `Ghost.readout`, for the
    outputs that show the hands — when the hands are drawn inside the
    scene and no hands' layer of that geometry runs to draw it
    (`Ghost.layer(…, hands=False)`). Its own SYSTEM line. Kept per node
    (a second hands node's readout is its own Ghost's)."""

    KIND = "layer"
    INPUTS: ClassVar[dict[str, str]] = {"geometry": GEOMETRY}
    OUTPUT = IMAGE
    MAKES = True

    def ghost(self, frame: Frame):
        geo = self.inputs["geometry"]
        return geo.ghost(frame) if geo is not None else None

    def run(self, frame: Frame) -> None:
        r, geo = frame.r, self.inputs["geometry"]
        frame.data[self.name] = None
        if geo is None:
            return
        gh = geo.ghost(frame)
        try:
            with frame.timed(self.name):
                drew = gh.layer(frame.size, frame.t, readout=True, now=geo.now(frame),
                                settled=True, hands=False)
            frame.data[self.name] = gh.readout if drew else None
        except Exception as e:  # noqa: BLE001 — the guide must not take the frame down
            r._hands_failed(e, frame.target, frame.vp, ghost=gh)
        got = frame.data[self.name]
        if got is not None:
            frame.readout, frame.readout_ghost = got, gh
        frame.stats["readout"] = bool(frame.stats.get("readout")) or got is not None

    def image(self, frame: Frame) -> moderngl.Texture | None:
        return frame.data.get(self.name)

    def readout_image(self, frame: Frame) -> moderngl.Texture | None:
        return frame.data.get(self.name)


def _advance_fx(frame: Frame) -> None:
    """Once a frame, before the outputs: any effect on, a
    placed one too — its clock moves once a frame whether or not its edge
    had a picture to fold (the first capture's, or the graph's
    before its first output when nothing is recorded)."""
    if frame.data.get("fx#advanced"):
        return
    frame.data["fx#advanced"] = True
    if (frame.fx_on or _live_now(frame)) and not frame.stats["chain_runs"]:
        frame.r.fx.state.advance_to(frame.t)


# ---------------------------------------------------------------- composite

_KEY_DEFAULT = KeyState()


class KeyNode(Node):
    """Black is clear on any picture: `image`'s picture with its
    dark parts transparent, by the node's knobs (`key.<of>.*`, `Frame.clear`),
    through `MaskPasses.key` into a frame texture of its own, once a frame.
    The build puts one after every node its graph keys (`Wiring.keys`) but
    a channel (keyed in its fit pass), so every consumer of that node reads
    it keyed; `of` is the keyed node's graph name. Its opacity, depth and
    whether it reads anything are its picture's. It makes no mask and reads
    none: a picture's own transparency, not a mask."""

    KIND = "key"
    INPUTS: ClassVar[dict[str, str]] = {"image": IMAGE}
    OUTPUT = IMAGE

    def __init__(self, name: str, of: str, image: Node | None = None):
        super().__init__(name, image=image)
        self.of = of

    def image(self, frame: Frame) -> moderngl.Texture | None:
        if self.name not in frame.data:
            src = self.inputs["image"]
            tex = picture(frame, src) if src is not None else None
            if tex is not None:
                with frame.timed(self.name):
                    tex = frame.r.mask_passes().key(tex, frame.key(self.name), frame.size,
                                                    frame.clear(self.of))
            frame.data[self.name] = tex
        return frame.data[self.name]

    def depth(self, frame: Frame) -> moderngl.Texture | None:
        src = self.inputs["image"]
        return src.depth(frame) if src is not None else None

    def alpha(self, frame: Frame) -> float:
        src = self.inputs["image"]
        return src.alpha(frame) if src is not None else 1.0

    def reads(self, frame: Frame) -> bool:
        src = self.inputs["image"]
        return src is not None and src.reads(frame)


class Composite(Node):
    """`over` laid on `under` (`Renderer.lay`), premultiplied at `over`'s
    opacity (`hands.<n>.alpha` for the hands' layer): `blend` "over" (`Ghost.composite`), "add", "screen", or "depth" — over, but
    hidden where the image on the `depth` port (the scene) has a visible surface nearer the
    eye (`render.LAYER_DEPTH_BIAS`), so a separate hands layer can still
    go behind the shape. `under` None is the ground (the clear at the
    renderer's `bg_alpha`); `under_alpha_of` names the composite whose
    under alpha `under` lies over that ground at (`alpha_of`; None: as it
    is). Painted into its consumer's framebuffer (the
    chain's input, before the effects: "through"), or made once a
    frame into a texture of its own for a consumer that needs one (the
    capture: the history with the hands). The layer failing here is
    caught: the picture is `under` alone and `Ghost.error` says why."""

    KIND = "composite"
    INPUTS: ClassVar[dict[str, str]] = {"under": IMAGE, "over": IMAGE, "depth": IMAGE}
    OUTPUT = IMAGE
    REFS: ClassVar[frozenset[str]] = frozenset({"depth"})

    def __init__(self, name: str, after: tuple[Node, ...] = (), blend: str = "over",
                 under_alpha_of: str | None = None, **inputs: Node | None):
        if blend not in BLENDS:
            raise ValueError(f"composite {name!r}: blend {blend!r}, one of {', '.join(BLENDS)}")
        super().__init__(name, after, **inputs)
        self.blend = blend
        # the composite (a wired one, its own name) whose under alpha
        # `under` is laid on at, over the ground; None paints `under` as it is
        self.under_alpha_of = under_alpha_of
        # the windows (indexes into `Frame.views`) whose
        # picture this composite heads, laying their hands through the
        # effects — while each has its hands muted it lays nothing over
        # (`_Build._mute_hands`); () for any other composite
        self.mute_hands: tuple[int, ...] = ()

    def muted(self, frame: Frame) -> bool:
        """Whether every window this composite's picture is for has its
        hands muted this frame (`mute_hands`): its `over` then lays nothing."""
        if not self.mute_hands:
            return False
        views = getattr(frame, "views", None) or ()
        return all(i < len(views) and not getattr(views[i].switches, "hands", True)
                   for i in self.mute_hands)

    def reads(self, frame: Frame) -> bool:
        return any(n is not None and n.reads(frame)
                   for n in (self.inputs["under"], self.inputs["over"]))

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        r, ctx, size = frame.r, frame.ctx, frame.size
        under = self.inputs["under"]
        a = 1.0 if self.under_alpha_of is None else alpha_of(frame, self.under_alpha_of)
        # (a channel straight in folds the alpha into its own fit:
        # `MediaNode.alpha_of`)
        folded = isinstance(under, MediaNode) and under.alpha_of == self.under_alpha_of
        if under is not None and a < 1.0 and not folded:
            # (made before the lay, into a texture of its own — never
            # `dst`'s: `dst`'s pool texture is held while it is made, as
            # for `over`; its own passes time themselves; a switch at off,
            # or on an unwired input, is not painted: the ground alone)
            tex = None
            if not (isinstance(under, SwitchNode) and under.selected(frame) is None):
                held = frame.data.setdefault("fx#held", set())
                guard = {id(t) for t, f in frame.pool(0) if f is dst} - held
                held |= guard
                try:
                    tex = picture(frame, under)
                finally:
                    held -= guard
            dst.use()
            ctx.viewport = (0, 0, *size)
            # (an under that keeps its holes lies over a clear ground, as
            # it does unfaded: its holes stay see-through)
            ctx.clear(0.0, 0.0, 0.0, 0.0 if under.keeps_alpha else frame.bg_alpha)
            if tex is not None and a > 0.0:
                r.lay(tex, dst, (0, 0, *size), blend="over", alpha=a,
                      opaque=r.fx.opaque and not under.keeps_alpha)
        elif under is None:
            dst.use()
            ctx.viewport = (0, 0, *size)
            ctx.clear(0.0, 0.0, 0.0, frame.bg_alpha)
        else:
            under.paint(frame, dst)
        over = self.inputs["over"]
        if over is None or self.muted(frame):
            return
        try:
            # (`dst`'s pool texture held while `over` is made — an
            # effect laid over, made on this ask, must never take the texture
            # this composite is painting into: `Effect._aux`'s guard)
            held = frame.data.setdefault("fx#held", set())
            guard = {id(t) for t, f in frame.pool(0) if f is dst} - held
            held |= guard
            try:
                tex = over.image(frame)
            finally:
                held -= guard
            if tex is None:
                return
            with frame.timed(self.name):
                # (on a keyed picture's holes — an `under` painted keeping
                # its alpha — the over adds its coverage)
                holes = self.keeps_alpha or (under is not None and under.keeps_alpha)
                lay(frame, self.blend, over, self.inputs["depth"], dst, (0, 0, *size),
                    r.fx.opaque and not holes)
        except Exception as e:  # noqa: BLE001 — the hands must not take the frame down
            # (said on the hands node whose layer was laid over, if it is one's)
            get = getattr(over, "ghost", None)
            r._hands_failed(e, frame.target, frame.vp, ghost=get(frame) if get else None)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        """Painted once a frame into a texture of its own (the renderer's
        frame texture under this node's name) for a consumer that needs a
        texture — the capture."""
        if self.name not in frame.data:
            tex, fbo = frame.r._frame_target(frame.key(self.name), frame.size)
            fbo.viewport = (0, 0, *frame.size)
            self.paint(frame, fbo)
            frame.data[self.name] = tex
        return frame.data[self.name]


def lay(frame: Frame, blend: str, over: Node, depth_of: Node | None,
        dst: moderngl.Framebuffer, rect: tuple, opaque: bool,
        flip: tuple[bool, bool] = (False, False)) -> None:
    """`over`'s picture into `dst`'s `rect` with `blend` (`Node.lay`): at
    its opacity; depth-aware against `depth_of`'s depth when the blend is
    "depth" and both have one (else plain over)."""
    scene_depth = depth_of.depth(frame) if (blend == "depth" and depth_of is not None) else None
    over.lay(frame, dst, rect, blend, opaque, flip, scene_depth)


# ---------------------------------------------------------------- fx

def _live_now(frame: Frame) -> frozenset[str]:
    """The effects of this frame's graph that are live (`FxState.live`: on
    with mix above 0 — no target, no order), asked once a frame — the runs' and the
    placed and wired ones', which `frame.fx_on` leaves out."""
    got = frame.data.get("fx#live")
    if got is None:
        st = frame.r.fx.state
        nodes = frame.graph.nodes.values() if frame.graph is not None else ()
        got = frame.data["fx#live"] = frozenset(
            n.effect for n in nodes if isinstance(n, Effect) and st.live(n.effect))
    return got


def _spare(frame: Frame, dst: moderngl.Framebuffer | None, hold: bool = False
           ) -> tuple[moderngl.Texture, moderngl.Framebuffer]:
    """A texture of the effects' pool (`FxChain.pool`, sized by the graph:
    `Graph.pool`) to paint an effect's input into: never `dst` (the one
    the effect writes) and never one held for the frame (an effect's
    image a second consumer still reads). The pool's two textures
    alternate down a straight run — the effect writing `dst` reads the
    other one, which the effect before it wrote from `dst`'s — so two are
    enough however long the run; one is added if none is free. `hold`
    keeps the texture for the rest of the frame."""
    held = frame.data.setdefault("fx#held", set())
    need = frame.graph.pool if frame.graph is not None else 2
    # (the pool at this frame's size — `Frame.pool`)
    pool = frame.pool(max(need, 2))
    for tex, fbo in pool:
        if fbo is not dst and id(tex) not in held:
            break
    else:
        tex, fbo = frame.pool(len(pool) + 1)[-1]
    if hold:
        held.add(id(tex))
    return tex, fbo


def is_generator(spec) -> bool:
    """Whether effect spec `spec` paints the whole frame from
    nothing — its Python half (`fx.HOOKS`) says `GENERATOR` (the
    Mandelbrot) — so it is built and drawn with no wire into its image."""
    return _says_generator(getattr(spec, "hook", "") if spec is not None else "")


def _says_generator(hook: str) -> bool:
    """Whether `fx.HOOKS`' module for `@hook` name `hook` says `GENERATOR`."""
    from . import fx  # here, not at the top: a hot reload of fx.py is seen

    return bool(getattr(fx.HOOKS.get(hook or ""), "GENERATOR", False))


def generators_of(state) -> frozenset[str]:
    """The effect instances of `state` (an `FxState`, or None)
    that run with nothing wired in (`runs_unfed`): `build_graph`'s
    `generators`, part of the built graph's key — a reload that makes a file
    a generator, or one no longer, builds again."""
    specs = getattr(state, "specs", None) or {}
    return frozenset(n for n in specs if runs_unfed(n))


class Effect(Node):
    """One effect node as an image node: one effect file's
    program (`fx.FxChain`) over its input. `effect` is the node's id
    as `FxState` knows it (`acid.1`, `acid.2`, `palette.1`) and its params are
    `<effect>.*`; the node's own `name` is the effect's (a slot's its
    own, `acid.1.slot.2`).

    **Off** this frame — not `FxState.live` (switched off, mix 0, the
    stack bypassed; no target and no order, its place is its
    wires) or its file never compiled — it is a read-through: its consumers get its input's
    picture (`paint` paints the input straight into the consumer's
    framebuffer, `image` is the input's), no pass runs and no texture is
    taken. **On**, it paints its input into a texture of the effects' pool
    and runs its pass from there into its consumer's framebuffer
    (`FxChain.run_one`) under `frame.timed(name)`: the SYSTEM page's line
    for it, in a frame it ran. Painted once a frame however many
    consumers read it: a node with more than one reader (`Graph.readers`)
    makes its picture once into a pool texture held for the frame
    (`image`) and shows that 1:1 into each.

    `run` does nothing: the pass runs when its consumer pulls it, like
    the history's and the composites' (the class docstring of the module:
    "materialised and painted images").

    **Placed** effects (`placed`: "after" / "into", or None for
    one the wires put where it is). One placed after a node that makes a texture (the
    scene, a hands' layer: `MAKES`; or after such an effect) folds that
    texture once, in its own `run`, into a pool texture held for the
    frame (`makes`): every consumer then reads that one picture — the
    history and the capture after the scene, the composites and the
    outputs laying the hands — and a source with no picture this frame
    (no hand drawn) leaves it none. On a layer (`see_through`) its pass
    keeps a see-through pixel see-through (`u_opaque` 0), and it is laid
    on at the layer's opacity, with its depth (`alpha`, `depth`). One on
    an output's picture (`into: output.<n>`) is run by that output
    (`fold`), on the frame texture the output settles on."""

    KIND = "effect"
    INPUTS: ClassVar[dict[str, str]] = {"image": IMAGE, "aux": IMAGE}
    OUTPUT = IMAGE
    TIMED = False            # a line on SYSTEM only in a frame it ran (`Graph.timed_in`)
    # its picture is laid over another (a composite's `over`:
    # `_Build.laid_over`), so its pass keeps its own alpha — an opaque
    # ground there would cover the picture under it wherever it draws nothing
    laid_over = False
    # `aux` is a second picture the pass reads, not the one it
    # bends — an effect placed after a node leaves an aux reading that node
    REFS: ClassVar[frozenset[str]] = frozenset({"aux"})

    def __init__(self, name: str, *, image: Node | None = None, node: str | None = None,
                 after: tuple[Node, ...] = (), placed: str | None = None):
        # a file that reads a field has a third port, `field`
        # (an instance's own ports, shadowing the class's: set, not declared)
        takes = effect_ports(name)[1]
        if FIELD_PORT in takes:
            self.__dict__["INPUTS"] = {**Effect.INPUTS, FIELD_PORT: FIELD}
        # one that reads a stack (`@takes stack stack`) has a port for it
        if takes.get(STACK_PORT) == STACK:
            self.__dict__["INPUTS"] = {**self.INPUTS, STACK_PORT: STACK}
        # a knob wired to a field — its port gains an input when a
        # wire lands (`_Build._fields`)
        self.depths: dict[str, float] = {}      # knob → its wire's depth
        super().__init__(node if node is not None else name, after, image=image)
        self.effect = name
        self.placed = placed          # "after" / "into" when the loadable patch places it

    @property
    def makes(self) -> bool:
        """Its source makes a texture in `run` (the scene, a layer, or an
        effect folding one): this effect folds it once in its own `run`."""
        src = self.inputs["image"]
        # (a source that paints itself straight in — the pattern's seed,
        # `PAINTS` — is painted; an effect of All outputs' run — `placed`
        # None — paints its input)
        return src is not None and self.placed is not None and (
            (src.MAKES and not src.PAINTS) or (isinstance(src, Effect) and src.makes))

    @property
    def see_through(self) -> bool:
        """Its picture is a layer's (premultiplied, see-through ground), or
        it is laid over another picture (`laid_over`)."""
        if self.laid_over:
            return True
        src = self.inputs["image"]
        while isinstance(src, (Effect, KeyNode)):     # (a keyed layer is a layer)
            src = src.inputs["image"]
        return src is not None and src.KIND == "layer"

    def reads(self, frame: Frame) -> bool:
        src = self.inputs["image"]
        if src is None:
            return self.generates(frame) and self.on(frame)
        return src.reads(frame)

    def generates(self, frame: Frame) -> bool:
        """Its file paints the whole frame from nothing — its
        Python half says `GENERATOR` (the Mandelbrot, `mandel.py`;
        `runs_unfed`, the rule the builder and `unfed` read) — so with no
        picture wired into `image` it still draws, over transparent black
        (`_pass`), where any other effect reads nothing."""
        return runs_unfed(self.effect)

    def run(self, frame: Frame) -> None:
        # what a hooked effect's Python half said last (the dream's
        # worker, waiting, one live dream) — its node's line on GRAPH
        said = getattr(frame.r.fx, "said", None)
        if isinstance(said, dict) and self.effect in said:
            self.said = said[self.effect]
        # folded here only where something reads it at the
        # frame's size — one only the faces or the pattern's layer read is
        # made at their size, when they pull it (`Graph.at_frame`)
        if (self.makes and self.on(frame)
                and (frame.graph is None or frame.graph.at_frame(self))):
            self._made(frame)

    def alpha(self, frame: Frame) -> float:
        src = self.inputs["image"]
        return src.alpha(frame) if src is not None else 1.0

    def depth(self, frame: Frame) -> moderngl.Texture | None:
        src = self.inputs["image"]
        return src.depth(frame) if src is not None else None

    def ghost(self, frame: Frame):
        """The `Ghost` whose layer this effect folds (its source's, through
        any effects between): an output laying it hands a presenter that
        Ghost's opacity — and its own layer's, for `hands.2`; None for a
        source that is no hands node's."""
        src = self.inputs["image"]
        while isinstance(src, Effect):
            src = src.inputs["image"]
        get = getattr(src, "ghost", None)
        return get(frame) if get is not None else None

    def _made(self, frame: Frame) -> moderngl.Texture | None:
        """The folded texture of a source that makes one (`makes`): made
        once a frame into a held pool texture, None while the source has
        no picture this frame."""
        if self.name not in frame.data:
            got = self.inputs["image"].image(frame)
            if got is not None:
                tex, fbo = _spare(frame, None, hold=True)
                self._one(frame, got, fbo)
                got = tex
            frame.data[self.name] = got
        return frame.data[self.name]

    def fold(self, frame: Frame, tex: moderngl.Texture) -> moderngl.Texture:
        """`tex` (an output's frame) through this effect into a held pool
        texture, once a frame — or `tex` itself while it is off (an
        effect placed into an output's picture, run by the output)."""
        if not self.on(frame):
            return tex
        if self.name not in frame.data:
            out, fbo = _spare(frame, None, hold=True)
            self._one(frame, tex, fbo)
            frame.data[self.name] = out
        return frame.data[self.name]

    def _aux(self, frame: Frame, avoid: moderngl.Framebuffer | None) -> moderngl.Texture | None:
        """The picture on the `aux` port this frame, or None with
        nothing wired: the source's texture when it made one, else painted
        once into a pool texture held for the frame — never `avoid`'s (the
        framebuffer this effect's pass writes: no pass reads the texture it
        writes)."""
        src = self.inputs.get(AUX)
        if src is None:
            return None
        key = self.name + "#aux"
        if key not in frame.data:
            held = frame.data.setdefault("fx#held", set())
            # `avoid`'s texture held while the aux is made, so neither the
            # source's own passes nor the paint below can take it
            guard: set[int] = set()
            if avoid is not None:
                guard = {id(t) for t, f in frame.pool(0) if f is avoid} - held
            held |= guard
            try:
                tex = src.image(frame)
                if tex is None:
                    tex, fbo = _spare(frame, avoid, hold=True)
                    src.paint(frame, fbo)
            finally:
                held -= guard
            frame.data[key] = tex
        return frame.data[key]

    def _one(self, frame: Frame, src: moderngl.Texture, dst: moderngl.Framebuffer) -> None:
        """This effect's pass from texture `src` into `dst`, timed and
        counted; a layer's keeps its see-through ground."""
        kw = self._kw(frame, dst, self._aux(frame, dst))
        with frame.timed(self.name):
            frame.r.fx.run_one(self.effect, src, dst, frame.t, **kw)
        frame.stats.setdefault("effects", []).append(self.name)

    def _kw(self, frame: Frame, dst: moderngl.Framebuffer,
            aux: moderngl.Texture | None) -> dict[str, Any]:
        """`run_one`'s keywords for this effect's pass into `dst`, the one
        place both passes (`_one`, `_pass`) take them from: its ground, its
        aux, and the field on its field port."""
        kw: dict[str, Any] = {"opaque": 0} if self.see_through else self._opaque(frame)
        if aux is not None:
            kw["aux"] = aux
        field = _field_of(self.inputs.get(FIELD_PORT), frame)
        if field is not None:
            kw["field"] = field
        # the stack on its stack port, a delay's kept frames
        src = self.inputs.get(STACK_PORT)
        if isinstance(src, Delay):
            got = src.stack(frame)
            if got is not None:
                kw["stack"] = got
        knobs = self._knobs(frame)
        if knobs:
            kw["knobs"] = knobs
        return kw

    def _knobs(self, frame: Frame) -> dict[str, tuple[moderngl.Texture, float]]:
        """Knob → (the field wired into it this frame, its wire's
        depth), for `run_one` — each knob port with a field made."""
        out = {}
        for port, depth in getattr(self, "depths", {}).items():
            tex = _field_of(self.inputs.get(port), frame)
            if tex is not None:
                out[port] = (tex, depth)
        return out

    @staticmethod
    def _opaque(frame: Frame) -> dict:
        """`run_one`'s `opaque` for a pass painted for `frame`: the frame's
        own (0 at another size: a face's intensity, `Frame.at`), or
        nothing — the chain's, the window's ground."""
        opaque = getattr(frame, "opaque", None)
        return {} if opaque is None else {"opaque": opaque}

    def on(self, frame: Frame) -> bool:
        """Whether this effect runs a pass this frame (see the class)."""
        key = self.name + "#on"
        got = frame.data.get(key)
        if got is None:
            got = frame.data[key] = (self.effect in _live_now(frame)
                                     and frame.r.fx.ready(self.effect))
        return got

    def own_size(self, frame: Frame) -> tuple[int, int] | None:
        """Its `image` input's: an effect after a
        delay, a resize or an echo runs at that size, in that size's pool,
        and is fitted into a consumer of another (`_own`). None when the
        input has no own size."""
        src = self.inputs["image"]
        return src.own_size(frame) if src is not None else None

    def _own(self, frame: Frame, own: tuple[int, int]) -> moderngl.Texture | None:
        """This effect's picture made at its own size `own` (the root frame
        at that size: `Frame.at`'s pool and data)."""
        root = frame.root
        return self.image(root if tuple(own) == tuple(root.size) else root.at(own))

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        src = self.inputs["image"]
        if src is None:
            if not self.generates(frame):
                return
            if not self.on(frame):
                # a generator off, with nothing wired in, has no
                # picture to read through: its consumer gets the ground, not
                # whatever its target held last; a
                # see-through ground where it is laid over another picture
                x, y, w, h = dst.viewport
                rect = (int(x), int(y), int(w), int(h))
                dst.use()
                frame.ctx.viewport = rect
                frame.ctx.clear(0.0, 0.0, 0.0, 0.0 if self.see_through else frame.bg_alpha,
                                viewport=rect)
                return
            # a generator with nothing wired in still draws
            readers = frame.graph.readers(self) if frame.graph is not None else 1
            if self.name in frame.data or readers > 1:
                self._make(frame, dst)
                super().paint(frame, dst)
                return
            self._pass(frame, dst)
            return
        own = self.own_size(frame)
        if own is not None and tuple(own) != tuple(frame.size):
            # made at its own size, laid in by cover
            tex = self._own(frame, own)
            if tex is not None:
                frame.r._refit(tex, dst, fit=OWN_FIT)
                return
            rect = tuple(dst.viewport)
            dst.use()
            frame.ctx.viewport = rect
            frame.ctx.clear(0.0, 0.0, 0.0, frame.bg_alpha, viewport=rect)
            return
        if not self.on(frame):
            src.paint(frame, dst)                 # read through: no pass, no texture
            return
        if self.makes:                            # folded once in `run`, shown 1:1
            super().paint(frame, dst)
            return
        readers = frame.graph.readers(self) if frame.graph is not None else 1
        if self.name in frame.data or readers > 1:
            # made once into a held texture that is never `dst` (a consumer
            # painting into a pool texture must not be shown it: a feedback
            # loop), then shown 1:1
            self._make(frame, dst)
            super().paint(frame, dst)
            return
        self._pass(frame, dst)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        src = self.inputs["image"]
        own = self.own_size(frame)
        if own is not None and tuple(own) != tuple(frame.size):
            # made at its own size, refitted once a frame into a
            # half-float target at the frame's (the `IMAGE` contract)
            key = self.name + "#fit"
            if key not in frame.data:
                tex = self._own(frame, own)
                out, fbo = frame.r._frame_target(frame.key(key), frame.size, dtype="f2")
                fbo.viewport = (0, 0, *frame.size)
                if tex is not None:
                    frame.r._refit(tex, fbo, fit=OWN_FIT)
                else:
                    fbo.use()
                    frame.ctx.viewport = (0, 0, *frame.size)
                    frame.ctx.clear(0.0, 0.0, 0.0, 0.0)
                frame.data[key] = out
            return frame.data[key]
        if not self.on(frame):
            return src.image(frame) if src is not None else None
        if self.makes:
            return self._made(frame)
        return self._make(frame, None)

    def _make(self, frame: Frame, avoid: moderngl.Framebuffer | None) -> moderngl.Texture:
        """This effect's picture for the frame, made once into a pool
        texture held for the rest of it: never `avoid` (the framebuffer the
        consumer asking paints into), never one held already. A held
        texture is never handed out again this frame, so a later
        consumer's `dst` cannot be it."""
        if self.name not in frame.data:
            tex, fbo = _spare(frame, avoid, hold=True)
            self._pass(frame, fbo)
            frame.data[self.name] = tex
        return frame.data[self.name]

    def _pass(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        """The input into a pool texture, then this effect's pass from it
        into `dst`; counted in `frame.stats["effects"]`. The timer brackets
        the pass alone (queries never nest: the input's own nodes time
        themselves before it)."""
        aux = self._aux(frame, dst)          # first: making it may take a spare
        # (and the field: making one may paint its own input into a spare)
        kw = self._kw(frame, dst, aux)
        tex, fbo = _spare(frame, dst)
        src = self.inputs["image"]
        if src is not None:
            src.paint(frame, fbo)
        else:                                # a generator over nothing
            fbo.clear(0.0, 0.0, 0.0, 0.0)
        with frame.timed(self.name):
            frame.r.fx.run_one(self.effect, tex, dst, frame.t, **kw)
        frame.stats.setdefault("effects", []).append(self.name)
        said = getattr(frame.r.fx, "said", None)       # (a hook's words)
        if isinstance(said, dict) and self.effect in said:
            self.said = said[self.effect]


def _faces_on(s, name: str) -> bool:
    """Does shape node `name` of view state `s` draw its faces
    (`<name>.faces`)? A state with no such node (a stand-in's) is asked as
    if it did."""
    return bool(getattr(getattr(s, "nodes", {}).get(name), "faces", True))


def _field_of(node: Node | None, frame: Frame) -> moderngl.Texture | None:
    """The field texture `node` made this frame, or None: no node, or none made."""
    return node.image(frame) if node is not None else None


class FieldEffect(Effect):
    """An effect instance whose file makes a field (`// @makes field`): a generator (Measure, no input), a converter (To field, a picture
    in) or an op (a field in). Its pass runs once a frame, when a consumer asks
    (`image`), into a float32 target at the frame's size, raw (`fx.FIELD_TAIL`):
    every consumer reads that one texture. It never paints into a picture: a
    picture port reads it through its `FieldPicture` (the build's `_taken`).
    Off — switched off, or a file that never compiled — it is its input field
    where it takes one, else no field (0).

    Its `image` port is always in `inputs` (None for a generator), so the walks
    that follow an effect's input stop at it; which ports a wire may go into is
    the file's (`effect_ports`)."""

    OUTPUT = FIELD
    MADE = "#field"

    def __init__(self, name: str, *, image: Node | None = None, node: str | None = None,
                 after: tuple[Node, ...] = ()):
        takes = effect_ports(name)[1]
        ports = {"image": takes.get("image", FIELD), "aux": IMAGE}
        if FIELD_PORT in takes:
            ports[FIELD_PORT] = FIELD
        self.__dict__["INPUTS"] = ports        # (its own, shadowing the class's)
        self.depths: dict[str, float] = {}     # as an `Effect`'s
        Node.__init__(self, node if node is not None else name, after, image=image)
        self.effect = name
        self.placed = "wire"

    @property
    def makes(self) -> bool:
        return False                       # (it folds nothing: `Effect.makes`)

    @property
    def see_through(self) -> bool:
        return False

    def reads(self, frame: Frame) -> bool:
        return True

    def run(self, frame: Frame) -> None:
        """Nothing: made when a consumer asks (`image`)."""

    def alpha(self, frame: Frame) -> float:
        return 1.0

    def depth(self, frame: Frame) -> moderngl.Texture | None:
        return None

    def ghost(self, frame: Frame):
        return None

    def own_size(self, frame: Frame) -> tuple[int, int] | None:
        return None                            # a field is at the frame's size

    def image(self, frame: Frame) -> moderngl.Texture | None:
        """The field, made once a frame."""
        key = self.name + self.MADE
        if key in frame.data:
            return frame.data[key]
        src = self.inputs.get("image")
        typ = self.INPUTS.get("image")
        if not self.on(frame):
            got = src.image(frame) if src is not None and typ == FIELD else None
            if got is None:
                got = self._zero(frame)
            frame.data[key] = got
            return got
        tex, fbo = frame.r._frame_target(frame.key(key), frame.size, dtype="f4")
        fbo.viewport = (0, 0, *frame.size)
        held = frame.data.setdefault("fx#held", set())
        pic = None
        if src is not None:
            pic = src.image(frame)
            if pic is None:                    # a picture that paints: once into a spare
                pic, spare = _spare(frame, fbo, hold=True)
                held.add(id(pic))
                src.paint(frame, spare)
        kw: dict = {"opaque": 0, "res": tuple(frame.size)}
        aux = self._aux(frame, fbo)
        if aux is not None:
            kw["aux"] = aux
        field = _field_of(self.inputs.get(FIELD_PORT), frame)
        if field is not None:
            kw["field"] = field
        knobs = self._knobs(frame)
        if knobs:
            kw["knobs"] = knobs
        with frame.timed(self.name):
            frame.r.fx.run_one(self.effect, pic if pic is not None else frame.r._blank, fbo,
                               frame.t, **kw)
        frame.stats.setdefault("effects", []).append(self.name)
        frame.data[key] = tex
        return tex

    def _zero(self, frame: Frame) -> moderngl.Texture:
        """No field: 0 everywhere, a scalar, made once a frame."""
        tex, fbo = frame.r._frame_target(frame.key(self.name + "#zero"), frame.size, dtype="f4")
        fbo.clear(0.0, 0.0, 0.0, 0.0)
        return tex

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        """Shown as a picture (a thumbnail, a stray reader): grey."""
        frame.r.fx.show_field(self.image(frame), dst)

    def fold(self, frame: Frame, tex: moderngl.Texture) -> moderngl.Texture:
        return tex


class FieldPicture(Node):
    """A field read as a picture: what a field wired into a
    picture port is to that port — the grey promotion (`fx.FxChain.show_field`:
    a scalar grey about mid-grey, a vector its x in red and y in green), at the
    consumer's size, opaque. One per field node a picture port reads, named
    `<field>(picture)` (the build's `_taken`): the drawn wire is the field's,
    as a mask's promotion is (`MaskPicture`). One way only: a picture into a
    field port is refused (`PICTURE_INTO_FIELD`)."""

    KIND = "field→picture"
    INPUTS: ClassVar[dict[str, str]] = {"field": FIELD}
    OUTPUT = IMAGE
    TIMED = False

    def __init__(self, name: str, field: Node | None = None, after: tuple[Node, ...] = ()):
        super().__init__(name, after, field=field)

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        tex = _field_of(self.inputs["field"], frame)
        if tex is not None:
            frame.r.fx.show_field(tex, dst)
            return
        dst.use()
        dst.clear(0.0, 0.0, 0.0, frame.bg_alpha, viewport=dst.viewport)

    def image(self, frame: Frame) -> moderngl.Texture | None:
        key = self.name + "#picture"
        if key not in frame.data:
            tex, fbo = frame.r._frame_target(frame.key(key), frame.size)
            fbo.viewport = (0, 0, *frame.size)
            self.paint(frame, fbo)
            frame.data[key] = tex
        return frame.data[key]


class Slot(Effect):
    """An effect's slot past the first: effect instance `effect` run again on
    another picture — `acid.1.slot.2` … — with the instance's knobs, its
    `FxState.live` and its clock, its own `image` and `aux`. Made only where a
    wire says one."""

    KIND = "effect"

    def __init__(self, name: str, of: str, image: Node | None = None,
                 after: tuple[Node, ...] = ()):
        super().__init__(of, image=image, node=name, after=after, placed="wire")


class Shown(Node):
    """An output's picture as an end: `shown(<source>)`, one per distinct
    source an output's `image` takes (`window_ports`: its own wire, else All
    outputs' by the meta controller's bus cable), shared by every output
    showing it. As an end it decides where the picture lands (`run`):
    straight into its one user's window when exactly one output takes it this
    frame (`Frame.users`, counted through the mutes) at the frame's size,
    unflipped, with no tap and no fold — else once into a frame texture under
    its name, for every output that takes it. The canvas's end (`Canvas`)
    paints into its frame texture while the GRAPH page asks, with no output
    on it too. Each end that runs is one of
    `stats["ends"]`, by name. An end is always itself: what is wired is what
    shows."""

    KIND = "shown"
    INPUTS: ClassVar[dict[str, str]] = {"image": IMAGE}
    OUTPUT = IMAGE

    def __init__(self, name: str, after: tuple[Node, ...] = (), **inputs: Node | None):
        super().__init__(name, after, **inputs)
        self.key = name               # its frame texture's and its routes' key
        self.chained = False          # an effect of the graph's run is on its way

    def run(self, frame: Frame) -> None:
        users = frame.users(self)
        # the canvas reads this end's texture, so it is never painted direct
        canvas = frame.canvas_wanted and getattr(frame.graph, "canvas_end", None) is self
        if not users and not canvas:
            return
        r, views, stats = frame.r, frame.views, frame.stats
        # (the one view it may paint straight into)
        only = views[users[0]] if len(users) == 1 and not canvas else None
        direct = (only is not None and only.target is not None
                  and getattr(only, "tap", None) is None
                  and tuple(only.rect[2:]) == frame.size
                  and not getattr(only.switches, "flip_x", False)
                  and not getattr(only.switches, "flip_y", False)
                  and not (frame.graph is not None and frame.graph.folds(users[0])))
        stats.setdefault("ends", []).append(self.key)
        try:
            if direct and only is not None:
                dst, tex = only.target, None
                dst.viewport = only.rect
            else:
                tex, dst = r._frame_target(self.key, frame.size)
                stats["direct"] = False
            self.paint(frame, dst)
            frame.frames[self.key] = tex
        except Exception as e:  # noqa: BLE001 — one end must not take the others down
            frame.failed.add(self.key)
            for i in users:
                r._view_failed(views[i], self.name, e)
            r._rebind(frame.target, frame.vp)

    def paint(self, frame: Frame, dst: moderngl.Framebuffer) -> None:
        """Its source into `dst`: the clocks moved and a chain run counted
        when an effect of the graph's run on its way is live this frame
        (`frame.fx_on`)."""
        src = self.inputs["image"]
        live = frame.fx_on and getattr(self, "chained", False)
        if live:
            frame.r.fx.state.advance_to(frame.t)
        if src is not None:
            src.paint(frame, dst)
        if live:
            frame.stats["chain_runs"] += 1


# ---------------------------------------------------------------- canvas

class Canvas(Node):
    """The picture behind the GRAPH page's nodes (`CANVAS`): the end the wire
    into `canvas.image` shows (a `Shown`, shared with any output showing the
    same picture), handed to the page as that end's frame texture
    (`Frame.canvas`). It runs only while the page asks (`Frame.
    canvas_wanted`); unasked, nothing pulls it (`Graph.pulled`), so what only
    it reads makes no picture and a delay only it reads records none
    (`Graph.canvas_only`). It never changes what a window shows: sharing an
    end with a window, it takes that end as the window's mutes leave it — a
    hands mute inside the chain (`Composite.mute_hands`) included."""

    KIND = "canvas"
    INPUTS: ClassVar[dict[str, str]] = {"image": IMAGE}
    OUTPUT = None
    TIMED = False

    def run(self, frame: Frame) -> None:
        end = self.inputs["image"]
        if frame.canvas_wanted and isinstance(end, Shown) and end.key not in frame.failed:
            frame.canvas = frame.frames.get(end.key)


# ---------------------------------------------------------------- output

class Output(Node):
    """One render output (`Renderer._compose`): the picture on its `image`
    port (its end, `Shown`; already there when painted direct, else shown
    1:1 or scaled into `outputs.fit`'s rect with the rest the view's
    ground), the layer on its `hands` port over it (`blend`, depth-aware
    against the `depth` port's scene), the readout, its mirror, its dim
    (master × its own) — or, for a view with a presenter, the `Handoff`
    that says the same five steps (a presenter lays the hands plain over:
    the depth stays in this context). What it shows this frame is
    `settle`'s: its wired end and layer, through its window's mutes."""

    KIND = "output"
    INPUTS: ClassVar[dict[str, str]] = {"image": IMAGE, "hands": IMAGE, "readout": IMAGE,
                                        "depth": IMAGE}
    OUTPUT = None
    REFS: ClassVar[frozenset[str]] = frozenset({"readout", "depth"})

    def __init__(self, name: str, index: int, after: tuple[Node, ...] = (),
                 blend: str = "over", **inputs: Node | None):
        super().__init__(name, after, **inputs)
        self.index = index            # the view it draws, in Frame.views
        self.blend = blend

    def _muted(self, frame: Frame) -> tuple[bool, bool]:
        """(the picture muted, the hands and guide muted) this frame: an
        output reads its window's mutes each frame, `picture` off
        ignores `image`, `hands` off ignores `hands` and the guide; never a
        rebuild."""
        sw = frame.views[self.index].switches
        return not getattr(sw, "picture", True), not getattr(sw, "hands", True)

    @property
    def folds(self) -> list[Effect]:
        """The effects placed into this output's picture (`into: output.<n>`),
        first applied first: they sit on its `image`
        port, between it and the end it shows (`Shown`)."""
        out: list[Effect] = []
        src = self.inputs["image"]
        while isinstance(src, Effect):
            out.append(src)
            src = src.inputs["image"]
        return out[::-1]

    def settle(self, frame: Frame) -> tuple[Node | None, tuple[Node, str] | None]:
        """(the end it shows this frame or None for its ground, (the layer
        laid over after it, its blend) or None) — through its window's
        mutes, nothing else (a hands mute inside a through chain is the
        composite's, `Composite.mute_hands`)."""
        key = self.name + "#settle"
        if key in frame.data:
            return frame.data[key]
        end = self.inputs["image"]
        while isinstance(end, Effect):            # the end behind its folds
            end = end.inputs["image"]
        over, blend = self.inputs["hands"], self.blend
        no_picture, no_hands = self._muted(frame)
        if no_picture:
            end = None
        if no_hands:
            over = None
        laid = (over, blend) if over is not None and over.image(frame) is not None else None
        frame.data[key] = got = (end, laid)
        return got

    def _stood_down(self, frame: Frame, folds: list[Effect]) -> None:
        """Each of `folds` dormant this frame in `Graph.dormant` (and
        `Graph.stood`, so the next frame takes the words out again):
        `palette into output 2 — output 2 stands down this frame`."""
        g = frame.graph
        if g is None:
            return
        n = self.name.partition(".")[2] or str(self.index + 1)
        for e in folds:
            if e.effect not in g.dormant:
                g.dormant[e.effect] = (f"{e.effect} into output {n} — output {n} "
                                       "stands down this frame")
                g.stood.add(e.effect)

    def run(self, frame: Frame) -> None:
        r, v = frame.r, frame.views[self.index]
        # the readout goes on every output that shows the hands, over,
        # through or in the scene: in its own layer the guide is in none.
        # the readout of the node wired to this output's port, and the
        # hands laid over by their own layer's Ghost (a second hands node's
        # on the glass, the first's in the scene on the projector)
        src = self.inputs["readout"] if not self._muted(frame)[1] else None
        ro = None if src is None else (src.readout_image(frame)
                                       if hasattr(src, "readout_image") else frame.readout)
        try:
            end, laid = self.settle(frame)
            if "routes" in frame.stats:          # what this output shows: (end, hands over)
                frame.stats["routes"][self.index] = (
                    end.key if end is not None else None, laid is not None)
            put = None
            # a layer through a placed effect is laid by the node (its
            # folded texture), not the Ghost's own `composite` — and so is
            # anything a wire lays on the hands port that is not a hands'
            # layer (the scene, a composite): only a HandsLayer is a Ghost's
            # picture
            laid_node = laid is not None and not isinstance(laid[0], HandsLayer)
            if laid is not None and (laid[1] != "over" or laid_node):
                over, blend = laid

                def put(tgt, rect, opaque, flip, over=over, blend=blend):
                    lay(frame, blend, over, self.inputs["depth"], tgt, rect, opaque, flip)
            ghosts: dict[str, Any] = {}
            if laid is not None and hasattr(laid[0], "ghost"):
                ghosts["ghost"] = laid[0].ghost(frame)
            if laid is not None:
                # (a presenter lays the hands at the laid node's own opacity)
                ghosts["hands_alpha"] = laid[0].alpha(frame)
            if laid_node:
                # a presenter lays the folded layer, not the Ghost's own (or
                # the wired node's picture)
                ghosts["hands_tex"] = laid[0].image(frame)
            get = getattr(src, "ghost", None)
            if ro is not None:
                # (the Ghost of the hands node whose readout it is: the
                # source's, else the one that split out the frame's)
                got = get(frame) if get is not None else None
                ghosts["readout_ghost"] = got if got is not None else frame.readout_ghost
            frames = frame.frames
            folds = self.folds
            if folds and end is not None and end.key not in frame.failed:
                # the frame this output settled on, through the effects
                # placed into it — this output's alone
                tex = frame.frames.get(end.key)
                if tex is not None:
                    for e in folds:
                        tex = e.fold(frame, tex)
                    frames = {**frame.frames, end.key: tex}
            elif folds and end is None:
                # a through output standing down to its ground: nothing to
                # fold this frame — say so where the build's dormant words
                # are read (`graph_words`, OUTPUT's `dormant:` lines)
                self._stood_down(frame, folds)
            with frame.timed(self.name):
                r._compose(v, end.key if end is not None else None, laid is not None,
                           frames, frame.failed, frame.size, ro, lay=put,
                           blend=laid[1] if laid is not None else "over", **ghosts)
        except Exception as e:  # noqa: BLE001 — one view must not take the others down
            r._view_failed(v, "output", e)
            r._rebind(frame.target, frame.vp)


# ---------------------------------------------------------------- the graph

class Graph:
    """Nodes and their order. `add` takes a node whose inputs are already
    in the graph (names unique); `order` is dependency order, settled when
    the graph is built: a depth-first walk from each node in the order
    they were added, dependencies first, so ties fall in insertion order
    (today's frame order). `evaluate` runs every node once.

    `readers` counts each node's consumers (an effect read by two is made
    once into a held texture), `pool` is how many textures the effects' pool
    needs for this graph, `effects` the effect instances the build had (the
    renderer builds again when a file comes or goes), `run` the effects the
    wires reach, in the order the wires put them.

    `insert` puts a placed effect on an edge after the graph is built
    (`build_graph`), `dormant` says why a placed effect has no node in this
    graph (`palette after hands — no hands layer this frame`), `notes` a
    placement refused at build (a loop), `folds` the effects placed into an
    output's picture."""

    def __init__(self, key: tuple = (), wiring: Wiring | None = None):
        self.key = key
        self.wiring = wiring if wiring is not None else EMPTY
        self.nodes: dict[str, Node] = {}
        self.order: list[Node] = []
        self.effects: tuple[str, ...] = ()       # the effect instances of its runs
        # the instances that run with no input (`runs_unfed`), as the build
        # was asked them — the graph's key, the builder reads the rule
        self.generators: tuple[str, ...] = ()
        self.dormant: dict[str, str] = {}        # placed effect → why it has no node
        # the entries of `dormant` written while the graph ran (an output's
        # folds skipped this frame: `Output.run`), taken out again before
        # the next frame runs — the build's own are never among them
        self.stood: set[str] = set()
        self.notes: list[str] = []               # placements refused at build
        # the effects placed by `after`/`into` (dormant ones included):
        # the renderer's `fx_on` ("an effect bends the picture") leaves them out
        self.placed_names: frozenset[str] = frozenset()
        # the effects the wires reach, first to last — the renderer's `fx_on`
        # is any of them live
        self.run: tuple[str, ...] = ()
        # the end the canvas shows (`Canvas`), None with nothing wired into it
        self.canvas_end: Shown | None = None
        self._readers: dict[str, int] = {}
        self._pool: int | None = None
        self._framed: frozenset[str] | None = None     # `at_frame`, settled
        # `pulled`, by the switches' picks (None: not yet asked)
        self._pulled: dict[tuple[int, ...], frozenset[str]] | None = None
        self._canvas_only: frozenset[str] | None = None     # `canvas_only`, settled

    def relink(self) -> None:
        """Count the readers and sort again after inputs were rewired in
        place (`insert`, a wire into an output's port)."""
        self._readers = {}
        for n in self.nodes.values():
            for src in n.inputs.values():
                if src is not None:
                    self._readers[src.name] = self._readers.get(src.name, 0) + 1
        self.order = self._sort()
        self._pool = self._framed = None
        self._pulled = None
        self._canvas_only = None

    def canvas_only(self) -> frozenset[str]:
        """The delay writes whose pictures only the canvas reads: each
        write of a delay on the canvas's side of the graph that no other
        consumer (an output, the capture, another node nothing reads)
        reaches, a delay standing for its write. Unasked, the canvas pulls
        none of them (`pulled`) and they record nothing (`evaluate`)."""
        got = getattr(self, "_canvas_only", None)
        if got is not None:
            return got
        writes = {n.delay: n for n in self.nodes.values() if isinstance(n, DelayWrite)}

        def reach(starts: list[Node]) -> set[str]:
            seen: set[str] = set()
            todo = list(starts)
            while todo:
                n = todo.pop()
                if n.name in seen:
                    continue
                seen.add(n.name)
                todo.extend(n.deps())
                if isinstance(n, Delay) and n.name in writes:
                    todo.append(writes[n.name])
            return seen

        canvases = [n for n in self.nodes.values() if isinstance(n, Canvas)]
        only: frozenset[str] = frozenset()
        if canvases and writes:
            others = reach([n for n in self.nodes.values() if self.readers(n) == 0
                            and not isinstance(n, (Canvas, DelayWrite))])
            mine = reach(canvases)
            only = frozenset(w.name for w in writes.values()
                             if w.name in mine and w.name not in others)
        self._canvas_only = only
        return only

    def folds(self, index: int) -> bool:
        """Whether output `index`'s picture goes through an effect placed
        into it: its end is then never painted direct."""
        return any(out.index == index and out.folds for out in self.outputs)

    def add(self, node: Node) -> Node:
        if node.name in self.nodes:
            raise ValueError(f"two nodes named {node.name!r}")
        for dep in node.deps():
            if self.nodes.get(dep.name) is not dep:
                raise ValueError(f"{node.name!r} depends on {dep.name!r}, not in the graph")
        self.nodes[node.name] = node
        for src in node.inputs.values():
            if src is not None:
                self._readers[src.name] = self._readers.get(src.name, 0) + 1
        self.order = self._sort()
        self._pool = self._framed = None
        self._pulled = None
        return node

    def at_frame(self, node: Node) -> bool:
        """Whether `node`'s picture is read at the frame's size: some port
        reads it that is not one asking a size of its own (`Node.SIZED`: the
        faces, the pattern's layer) — through an effect or a switch, whatever
        reads it. A node nothing reads counts as read there. Settled with the
        graph."""
        if self._framed is None:
            readers: dict[str, list[tuple[Node, str]]] = {}
            for c in self.nodes.values():
                for port, src in c.inputs.items():
                    if src is not None:
                        readers.setdefault(src.name, []).append((c, port))
            memo: dict[str, bool] = {}

            def framed(n: Node) -> bool:
                if n.name not in memo:
                    memo[n.name] = False           # (a loop reads it nowhere new)
                    got = readers.get(n.name, [])
                    memo[n.name] = not got or any(
                        port not in c.SIZED
                        and (not isinstance(c, (Effect, SwitchNode)) or framed(c))
                        for c, port in got)
                return memo[n.name]

            self._framed = frozenset(n.name for n in self.nodes.values() if framed(n))
        return node.name in self._framed

    def readers(self, node: Node) -> int:
        """How many input ports of this graph's nodes read `node`."""
        return self._readers.get(node.name, 0)

    @property
    def pool(self) -> int:
        """The textures the effects' pool needs (`FxChain.pool`): none
        without an effect node; two for straight runs (each effect reads
        the one its consumer does not write); one more for each effect
        read by more than one node, whose picture is held for the frame —
        and for each placed effect that folds a made texture
        (`Effect.makes`) or an output's frame (`Output.folds`), whose
        picture is held too. Settled with the graph (asked once a pass)."""
        if self._pool is None:
            effects = [n for n in self.order if isinstance(n, Effect)]
            folded = {id(e) for out in self.outputs for e in out.folds}
            # and one for each aux a pass paints (`Effect._aux`)
            self._pool = (2 + sum(1 for n in effects
                                  if self.readers(n) > 1 or n.makes or id(n) in folded)
                          + sum(1 for n in effects if n.inputs.get(AUX) is not None)
                          ) if effects else 0
        return self._pool

    def _sort(self) -> list[Node]:
        done: list[Node] = []
        seen: set[int] = set()

        def visit(n: Node) -> None:
            if id(n) in seen:
                return
            seen.add(id(n))
            for d in n.deps():
                visit(d)
            done.append(n)

        for n in self.nodes.values():
            visit(n)
        return done

    @property
    def timed(self) -> list[str]:
        """The names the GPU timer reports, one per node, in order: every
        node that times itself (`TIMED`), and every solid geometry a scene
        draws — the scene times those draws under the geometry's name
        (decided by the consumer edge, so one hands node may feed a scene and
        a layer and its line is its in-scene draws)."""
        held = self.in_scene()
        return [n.name for n in self.order if n.TIMED or n.name in held]

    def timed_in(self, frame: Frame) -> list[str]:
        """`timed` with the effect nodes that ran a pass this frame
        (`frame.stats["effects"]`) in their places: the
        names the renderer hands the timer for the frame, so the SYSTEM
        page has a line per effect that ran and none for one that is off."""
        held = self.in_scene()
        ran = set(frame.stats.get("effects", ()))
        return [n.name for n in self.order if n.TIMED or n.name in held or n.name in ran]

    def in_scene(self) -> set[str]:
        """The names of the solid geometries some scene of this graph draws."""
        return {g.name for n in self.order if isinstance(n, Scene)
                for g in n.geometries() if g.SOLID}

    @property
    def outputs(self) -> list[Output]:
        return [n for n in self.order if isinstance(n, Output)]

    def pulled(self, frame: Frame) -> frozenset[str]:
        """The nodes some consumer pulls this frame: every node
        on a path from one nothing reads (an output, the capture, the
        pattern, a delay's write; the canvas, and each write
        only it reads (`canvas_only`), while the GRAPH page asks for it)
        that runs through each switch's picked input alone. A branch only an unpicked input reads is not made: its folds
        do not run (`evaluate`) and nothing pulls its picture, so its
        channels are not read or uploaded. Every node with no switch in the
        graph; with switches, settled once per set of picks — `select`
        moving is a lookup, never a rebuild."""
        switches = [n for n in self.order if isinstance(n, SwitchNode)]
        cache = getattr(self, "_pulled", None)          # (a graph made before a reload lacks it)
        if cache is None:
            cache = self._pulled = {}
        asked = bool(getattr(frame, "canvas_wanted", False))
        key = (asked, *(sw.index(frame) for sw in switches))
        got = cache.get(key)
        if got is not None:
            return got
        idle = frozenset() if asked else self.canvas_only()
        todo = [n for n in self.nodes.values() if self.readers(n) == 0
                and (asked or not isinstance(n, Canvas)) and n.name not in idle]
        seen: set[str] = set()
        while todo:
            n = todo.pop()
            if n.name in seen:
                continue
            seen.add(n.name)
            if isinstance(n, SwitchNode):
                picked = n.selected(frame)
                todo.extend([picked, *n.after] if picked is not None else n.after)
            else:
                todo.extend(n.deps())
        if len(cache) >= 256:         # (eight switches flicked at random: bounded)
            cache.clear()
        got = cache[key] = frozenset(seen)
        return got

    def evaluate(self, frame: Frame) -> None:
        """Run the frame: each node once, in order — but a node that makes
        its picture in `run` (`MAKES`, an effect folding a made texture)
        that no consumer pulls this frame (`pulled`: behind a switch's
        unpicked input), which makes nothing, and a delay's write nothing
        pulls (the canvas's own, unasked: `canvas_only`), which records
        nothing."""
        frame.graph = self
        for name in self.stood:                   # last frame's run-time words
            self.dormant.pop(name, None)
        self.stood.clear()
        pulled = self.pulled(frame)
        for node in self.order:
            if node.name not in pulled and (node.MAKES
                                            or isinstance(node, (Effect, DelayWrite))):
                continue
            if isinstance(node, Output):
                _advance_fx(frame)       # (a frame with no capture too)
            node.run(frame)

    def __repr__(self) -> str:
        return "Graph(" + " → ".join(n.name for n in self.order) + ")"


def graph_key(views: list[View]) -> tuple:
    """What selects the graph besides the wiring: the views' count. A window's mutes, size, flips and presenter are read when
    its nodes run — a mute never rebuilds."""
    return (len(views),)


def _upstream(node: Node) -> set[int]:
    """The ids of every node `node` depends on, through its inputs and `after`."""
    ups: set[int] = set()
    todo = [node]
    while todo:
        for d in todo.pop().deps():
            if id(d) not in ups:
                ups.add(id(d))
                todo.append(d)
    return ups


# ---------------------------------------------------------------- the wired frame

def build_graph(views: list[View], wiring: Wiring | None = None,
                effects: tuple[str, ...] = (), bus_cuts: BusCuts | None = None,
                generators: tuple[str, ...] = ()) -> Graph:
    """A wired frame as a graph: only what the
    wires reach (`reaches`: a path to an output's port, All outputs', or
    the look-back's capture) is built — `{"frame": "wired"}` alone is the
    outputs and nothing else, black. No node is made before the wires say
    it; the switches build nothing (`Graph.key` is the views' count: a mute
    is the window's, read each frame by its `Output`).

    The build, by `_Build`: every reached name its node, made once what it
    reads is made (the shape and the hands as geometry; the scene, the
    clouds and the `scene.geometry` wires' sources in wire order, drawn
    see-through when a composite's `over` reads it; the look-back
    over `lookback.image`, its cover the wire into `lookback.cover`
    (`scene.cover`, the scene's mask pin); each hands layer and guide
    drawing the hands node wired into its `hands` (none: empty) — a guide
    is its layer's split-out picture while that layer is built on the same
    hands; the clouds by the section's wires into the scene, as the shape; a
    composite's and an output's depth the wire into its `depth`, an
    output's hands laid as their layer's `laid` says; effects, their slots,
    composites (each `under` at the composite's own under alpha, a channel
    straight in fitted at it), switches, channels, the pattern, delays and
    ring pictures);
    then one `Shown` per distinct picture an output or the canvas
    (`canvas.image`, `Canvas`) takes; then the capture
    (`lookback.capture`'s) after every end and every delay's write; then one
    `Output` per view, each port its own wire else All outputs' by the bus
    cable `bus_cuts` has standing (`window_ports`; None: the meta controller as it
    ships, every cable standing), through its window's mutes.

    Every frame is this one's, and nothing is built that the wiring does not
    say — None is the empty frame (`EMPTY`, black), and an unwired `Wiring` is
    refused: it is an old loadable patch's, which the one-way migration wires
    (`graphmigrate.wired_wiring`); placements are wires, so none is placed
    here. The render nodes are named `hands.1`, `hands.1.layer`, `hands.1.guide`,
    `lookback`, `lookback(capture)`, `lookback(cover)`, `channel.a`,
    `channel.a(composite)` (a composite's own fit of its `under`): the SYSTEM lines and `Graph.timed` say them. A wire into an output this environment
    has not open builds nothing (dormant, `no output 3 this frame`)."""
    wiring = wiring if wiring is not None else EMPTY
    if not wiring.wired:
        raise ValueError(UNWIRED_WIRING)
    g = Graph(graph_key(views), wiring)
    g.effects = tuple(effects)
    # the effects that run with nothing wired in (`generators_of`),
    # kept as part of the key — `_Build` reads the rule itself (`runs_unfed`)
    g.generators = tuple(generators)
    g.bus_cuts = bus_cuts if bus_cuts is not None else BusCuts()
    _Build(g, wiring, len(views), g.bus_cuts).build()
    return g


def _kind(name: str) -> str | None:
    """A wired frame's kind of `name` (`wire_node_kind(…, wired=True)`)."""
    return wire_node_kind(name, wired=True)


# the order the reached names are first asked for (each makes what it reads
# first): the frame's own nodes first
_RANKS = ("pattern", "shape", "hands", "scene", "layer", "guide")


def _build_rank(name: str) -> tuple[int, str]:
    kind = _kind(name)
    return (_RANKS.index(kind) if kind in _RANKS else len(_RANKS)), name


def _effects_of(node: Node | None) -> list[Effect]:
    """The effects (slots too) a picture runs through, first first."""
    out: list[Effect] = []
    while isinstance(node, Effect):
        out.insert(0, node)
        node = node.inputs["image"]
    return out


def _number_order(node: Node) -> int:
    """A node's number (`scene` 1, `scene.2` 2, `shape.3` 3 …): the order
    the cameras of the geometries are chosen in (`set_seen_through`) and
    the frame's own nodes of a kind run in."""
    return node_number(node.name) or 1


def set_seen_through(built: list[Node], outputs: list[Node],
                     writes: dict[str, Node] | None = None) -> None:
    """Each geometry's `seen_through`: the camera node it is drawn through
    outside a scene's pass (`seen_by`) — its hands' settle, a body mask's
    polygon. The camera wired into the first scene, by number, that draws it
    (straight or through an instancing node); for a hands node no scene
    draws, the camera of the first scene whose depth its layer is laid
    against (at an output or by a depth composite); else None, the default
    camera."""
    scenes = sorted((n for n in built if isinstance(n, Scene)), key=_number_order)
    for scene in scenes:
        for g in scene.geometries():
            base = g.inputs.get("geometry") if isinstance(g, Instances) else g
            for node in (g, base):
                if node is not None and not hasattr(node, "seen_through"):
                    vars(node)["seen_through"] = scene.camera
    laid: list[tuple[Node | None, Node | None]] = []
    for node in [*built, *outputs]:
        if isinstance(node, Composite) and node.blend == "depth":
            laid.append((node.inputs.get("over"), node.inputs.get(DEPTH_PORT)))
        elif isinstance(node, Output) and node.inputs.get(DEPTH_PORT) is not None:
            laid.append((node.inputs.get("hands"), node.inputs.get(DEPTH_PORT)))
    for over, depth in laid:
        if not isinstance(depth, Scene):
            continue
        for layer in layers_behind(over, writes):
            hands = layer.inputs.get("geometry")
            if hands is not None and not hasattr(hands, "seen_through"):
                vars(hands)["seen_through"] = depth.camera


def layers_behind(node: Node | None, writes: dict[str, Node] | None = None) -> list[HandsLayer]:
    """The hands layers picture `node` shows, through every pass that hands
    one picture on unchanged in kind — an effect or its slot (`image`), a
    resize (`image`), a delay (its write's `image`: `writes`, delay name →
    `DelayWrite`) and a switch (any of its inputs: which one is a value)
    — the one walk for how a layer is laid on (`_laid_of`) and for a depth
    composite's layer (`HandsLayer.in_world`)."""
    out: list[HandsLayer] = []
    todo, seen = [node], set()
    while todo:
        n = todo.pop()
        if n is None or id(n) in seen:
            continue
        seen.add(id(n))
        if isinstance(n, HandsLayer):
            out.append(n)
        elif isinstance(n, (Effect, ResizeNode)):
            todo.append(n.inputs.get("image"))
        elif isinstance(n, SwitchNode):
            todo.extend(reversed([n.inputs.get(p) for p in SWITCH_PORTS]))
        elif isinstance(n, Delay) and writes:
            w = writes.get(n.name)
            todo.append(w.inputs.get("image") if w is not None else None)
    return out


def _laid_of(node: Node | None, writes: dict[str, Node] | None = None) -> str:
    """How a picture on an output's hands port is laid on: a
    hands layer's own `laid` (through the passes placed on it,
    `layers_behind`), else over."""
    found = layers_behind(node, writes)
    return getattr(found[0], "laid", "over") if found else "over"


def _through_chain(node: Node | None) -> bool:
    """Whether picture `node` is a chain of slots over a composite laying a
    hands layer on — "hands through the effects" as wiring. Order only:
    such a chain is added right after the run; it shows exactly as wired."""
    while isinstance(node, Slot):
        node = node.inputs["image"]
    return isinstance(node, Composite) and isinstance(node.inputs["over"], HandsLayer)


class _Build:
    """`build_graph`'s work: the reached wires made into nodes, added to `g`
    in the frame's order (the frame's own nodes, the run, each through's
    composite and slots, the ends, the capture, the outputs)."""

    def __init__(self, g: Graph, wiring: Wiring, count: int, bus_cuts: BusCuts | None = None):
        self.g, self.wiring, self.count = g, wiring, count
        self.bus_cuts = bus_cuts if bus_cuts is not None else BusCuts()     # the bus cables
        self.have = set(g.effects)
        wires = tuple(getattr(wiring, "wires", ()))
        # a wire into an output this environment has not open (`output.3` with two
        # windows) reaches nothing — what only it shows is not built (a window
        # opened is a new count, so a new graph that builds it); said dormant
        self.closed = [w for w in wires if _kind(w.node) == "output" and w.node != ALL_OUTPUTS
                       and int(w.node.partition(".")[2]) > count]
        self.reached = _wired_reach([w for w in wires if w not in self.closed])
        self.wires = [w for w in wires if (w.src in self.reached or w.src == GROUND)
                      and (_is_sink(w) or w.node in self.reached)]
        self.into: dict[str, list[Wire]] = {}
        for w in self.wires:
            self.into.setdefault(w.dst, []).append(w)
        self.blends = {c.name: c.blend for c in getattr(wiring, "composites", ())}
        self.slot_names = {x.name for x in getattr(wiring, "slots", ())}
        self.draws = {h.n: h.draw for h in wiring.nodes()}
        self.made: dict[str, Node | None] = {}       # a wire's name → what it reads as
        self.built: list[Node] = []                  # every node made, in order
        # each point cloud the section declares, by name → the device it names
        self.cloud_roles = {c.name: c.device for c in getattr(wiring, "clouds", ())}
        # the layers' blends (`laid` is the hands entry's own word, how its
        # layer is laid on wherever an output lays it — not one global over
        # every output)
        self.laid = {getattr(wiring, "laid_on", 1): wiring.blend}
        # each scene's cover, by its scene
        self.covers: dict[str, Cover] = {}
        self.ends: list[Shown] = []
        self._ends: dict[int, Shown] = {}
        self._names: set[str] = set()
        self._pictures: dict[int, Node] = {}  # each mask read as a picture (or field)

    # ---- the wires

    def _one(self, dst: str) -> Wire | None:
        got = self.into.get(dst)
        return got[0] if got else None

    def laid_over(self, src: str, seen: frozenset[str] = frozenset()) -> bool:
        """Whether `src`'s picture is laid over another picture: wired into
        the `over` of a composite that blends by it
        (over, depth — "add" ignores it: black adds nothing), straight or
        through effects or cuts. A scene laid over clears see-through
        (`Scene.ground` 0) and the effects between keep that ground
        (`Effect.laid_over`), so the picture covers what is under it only
        where it draws. A cut's `image` is a picture path like an effect's
        (its `mask` is not) — `CUT_FS` multiplies the alpha it is given, so
        the see-through ground passes through it, and where the mask passes
        the picture is what it would be without the cut. A segment's `image`
        likewise, when its `fg` or `bg` pin is laid over — each is its input,
        cut or (before a matte, off, in the preview) whole, so it keeps the
        input's see-through ground."""
        for w in self.wires:
            if w.src != src or w.node in seen:
                continue
            kind = _kind(w.node)
            if ((kind == "composite" and w.port == "over"
                        and self.blends.get(w.node, "over") != "add")
                    or (kind in ("effect", "cut") and w.port == "image"
                        and self.laid_over(w.node, seen | {w.node}))
                    # a segment's image is a picture path to its fg and bg
                    # pins (each its input, cut or whole)
                    or (kind == "segment" and w.port == "image"
                        and any(self.laid_over(f"{w.node}.{p}", seen | {w.node})
                                for p in ("fg", "bg")))):
                return True
        return False

    def _from(self, dst: str) -> Node | None:
        """What the wire into `dst` reads, made (None: no wire, or nothing)
        — a mask into a picture port as its picture (`_taken`)."""
        w = self._one(dst)
        return self._taken(self.node(w.src), w) if w is not None and w.src != GROUND else None

    def _taken(self, src: Node | None, w: Wire) -> Node | None:
        """`src` as wire `w`'s port takes it: a mask into a
        picture port is read through its one `MaskPicture`; anything else
        as it is."""
        if src is None or src.OUTPUT not in (MASK, FIELD):
            return src
        kind = _kind(w.node)
        takes = effect_ports(w.node)[1] if kind == "effect" else WIRED_TAKES.get(kind, {})
        if takes.get(w.port) != IMAGE:
            return src
        got = self._pictures.get(id(src))
        if got is None:
            # (a field into a picture port reads as grey)
            made = (MaskPicture(f"{src.name}(picture)", mask=src) if src.OUTPUT == MASK
                    else FieldPicture(f"{src.name}(picture)", field=src))
            got = self._pictures[id(src)] = self._keep(made)
        return got

    def _unique(self, name: str) -> str:
        out = name
        while out in self._names or out == COVER:
            out = f"fx.{out}"
        self._names.add(out)
        return out

    def _keep(self, node: Node) -> Node:
        self._names.add(node.name)
        self.built.append(node)
        return node

    # ---- the nodes

    def node(self, name: str) -> Node | None:
        """Wire name `name`'s node, made on the first ask (what it reads
        first); a name read through (an effect whose file this build lacks)
        is what it reads."""
        if name in self.made:
            return self.made[name]
        self.made[name] = None                       # (a loop reads nothing: refused at read)
        got = self.made[name] = self._keyed(name, self._make(name))
        return got

    def _keyed(self, name: str, got: Node | None) -> Node | None:
        """`got`, the node built for `name`, keyed when the wiring
        keys `name` (black is clear) and it makes a picture — a channel in
        its own fit pass (`MediaNode.keyed`), anything else read through a
        `KeyNode` its consumers read instead."""
        if (got is None or name not in getattr(self.wiring, "keys", ())
                or got.OUTPUT != IMAGE or isinstance(got, KeyNode)):
            return got
        if isinstance(got, MediaNode):
            got.keyed = name
            got.keeps_alpha = self._keeps(name)
            return got
        key = self._keep(KeyNode(f"{name}(key)", name, image=got))
        key.keeps_alpha = self._keeps(name)
        return key

    def _keeps(self, name: str) -> bool:
        """Whether keyed node `name`'s picture keeps its holes — laid over
        another (`laid_over`), laid under one (a composite's `under`: its
        black shows the ground under it, `Composite.keeps_alpha`), stacked
        (`_stacked`), or through a switch that is one of those (a switch
        paints its pick straight into its consumer). Asked of keyed nodes alone, so no
        unkeyed picture changes how it paints. A search by node, each switch
        asked once however many wires reach it (a path search is exponential
        in a reconverging chain of switches)."""
        todo, seen = [name], {name}
        while todo:
            at = todo.pop()
            if self.laid_over(at) or self._stacked(at) or any(
                    w.src == at and w.port == "under" and _kind(w.node) == "composite"
                    for w in self.wires):
                return True
            for w in self.wires:
                if w.src == at and w.node not in seen and _kind(w.node) == "switch":
                    seen.add(w.node)
                    todo.append(w.node)
        return False

    def _stacked(self, name: str) -> bool:
        """Whether `name`'s picture goes into a delay a stack reader reads —
        its coverage is then kept for the reader's over (keyed black recorded
        opaque would cover the older copies)."""
        delays = {w.node for w in self.wires
                  if w.src == name and w.port == "image" and _kind(w.node) == "delay"}
        return any(w.src in delays and w.port == STACK_PORT for w in self.wires)

    def _make(self, name: str) -> Node | None:
        kind = _kind(name)
        if kind == SHAPE_KIND:
            return self._keep(Shape(name, faces=self._from(f"{name}.faces")))
        if kind == "hands":
            n = split_instance(name)[1]
            return self._keep(Hands(wired_hands_name(n), draw=self.draws.get(n, "solid")))
        if kind == "cloud":
            # a declared cloud, the device its entry names ("" none:
            # built, drawing nothing — its node says why)
            if name not in self.cloud_roles:
                self.g.dormant[name] = f"no {name} node in this graph (add one: {{\"kind\": \"cloud\"}})"
                return None
            return self._keep(PointCloud(name, self.cloud_roles[name]))
        if kind == "layer":
            # the hands it draws are the wire into its `hands` (none: an empty layer)
            n = split_instance(hands_of(name))[1]
            layer = HandsLayer(wired_layer_name(n), geometry=self._from(f"{name}.hands"))
            layer.laid = self.laid.get(n, "over")
            return self._keep(layer)
        if kind == "guide":
            hands = hands_of(name)
            src = self._one(f"{name}.hands")
            mine = self._one(f"{hands}.layer.hands")
            if (f"{hands}.layer" in self.reached and src is not None and mine is not None
                    and mine.src == src.src):
                # its layer's own split-out guide: the layer draws the same
                # hands, so it draws their guide too (one pass, as ever)
                return self.node(f"{hands}.layer")
            n = split_instance(hands)[1]
            return self._keep(Readout(wired_guide_name(n), geometry=self._from(f"{name}.hands")))
        pin = scene_pin(name)
        if pin is not None and pin[1] == "cover":
            # a scene's faces' coverage mask, made once (each scene its own)
            of = pin[0]
            if of not in self.covers:
                scene = self.node(of)
                if scene is not None:
                    self.covers[of] = self._keep(Cover(cover_name(of), of=of, scene=scene))
            return self.covers.get(of)
        if pin is not None:
            return self.node(pin[0])              # (a depth is its scene's: `Node.depth`)
        if kind == "scene":
            # any number, each a picture of the one world — what it may see
            # the wires into its `geometry`, through the camera wired into
            # its `camera` (a camera is state, no node of the graph)
            geos = [self.node(w.src) for w in self.into.get(f"{name}.geometry", ())]
            cam = self._one(f"{name}.camera")
            return self._keep(Scene(name, geometries=[x for x in geos if x is not None],
                                    ground=0.0 if self.laid_over(name) else None,
                                    camera=cam.src if cam is not None else None))
        if kind == "channel":
            c = name.partition(".")[2]
            return self._keep(MediaNode(channel_name(c), c))
        if kind == PATTERN_KIND:
            w = self._one(f"{name}.media")
            if w is not None and _kind(w.src) == "channel":
                return self._keep(PatternNode(name, channel=w.src.partition(".")[2]))
            return self._keep(PatternNode(name, media=self._from(f"{name}.media")))
        if kind in ("effect", "slot"):
            return self._effect(name, kind)
        if kind == "composite":
            # its blend its own, its depth the wire into its `depth` (none:
            # no depth test), its `under` at its own under alpha
            chan = self._under_channel(name)
            if chan:
                # a channel straight in: the composite's own fit of it, its
                # under alpha folded in (`channel.a(composite.2)`); keyed,
                # its black shows the ground under it
                media = MediaNode(f"{channel_name(chan)}({name})", chan, alpha_of=name)
                if channel_name(chan) in getattr(self.wiring, "keys", ()):
                    media.keyed = channel_name(chan)
                    media.keeps_alpha = True
                under: Node | None = self._keep(media)
            else:
                under = self._from(f"{name}.under")
            comp = Composite(self._unique(name), blend=self.blends.get(name, "over"),
                             under=under, over=self._from(f"{name}.over"),
                             depth=self._from(f"{name}.{DEPTH_PORT}"), under_alpha_of=name)
            # (an `under` with holes keeps them: the over adds its coverage
            # there, and the composite's picture keeps its alpha)
            comp.keeps_alpha = under is not None and under.keeps_alpha
            return self._keep(comp)
        if kind == "switch":
            return self._keep(SwitchNode(name, **{p: self._from(f"{name}.{p}")
                                                  for p in SWITCH_PORTS
                                                  if self._one(f"{name}.{p}") is not None}))
        if kind == "delay":
            return self._keep(Delay(name))
        if kind == "resize":
            # made where the wires reach it; fed by nothing, it builds
            # nothing (as an unfed effect)
            src = self._from(f"{name}.image")
            if src is None:
                self.g.dormant[name] = f"{name} is fed by nothing here: wire its input"
                return None
            return self._keep(ResizeNode(name, image=src))
        if kind == "matte":
            # as a resize — fed by nothing, it builds nothing
            src = self._from(f"{name}.image")
            if src is None:
                self.g.dormant[name] = f"{name} is fed by nothing here: wire its input"
                return None
            return self._keep(MatteNode(name, image=src))
        if kind == "cut":
            # fed no picture, it builds nothing (as a matte);
            # no mask wired, it is its picture through (the node's own rule)
            src = self._from(f"{name}.image")
            if src is None:
                self.g.dormant[name] = f"{name} is fed by nothing here: wire its image"
                return None
            return self._keep(CutNode(name, image=src, mask=self._from(f"{name}.mask")))
        if kind == "segment":
            # fed no picture, it builds nothing (as a matte) — and its worker
            # never starts
            src = self._from(f"{name}.image")
            if src is None:
                self.g.dormant[name] = f"{name} is fed by nothing here: wire its image"
                return None
            return self._keep(SegmentNode(name, image=src))
        if kind == "bodymask":
            # its body is the cloud wired into its `cloud` (none: a mask that
            # passes nothing)
            return self._keep(BodyMaskNode(name, cloud=self._from(f"{name}.cloud")))
        if kind == INSTANCES_KIND:
            # the copies of the geometry wired in — fed by nothing, it builds
            # nothing (as a resize)
            src = self._from(f"{name}.geometry")
            if src is None:
                self.g.dormant[name] = INSTANCES_UNFED.format(name=name)
                return None
            return self._keep(Instances(name, geometry=src))
        if kind == "handmask":
            # its hands are the wire into its `hands` (none: a mask that
            # passes nothing, as a layer with none draws nothing)
            # and the camera it sees them through the wire into its `camera`
            # (none: the hands layer's; a camera is state, no node of the graph)
            cam = self._one(f"{name}.camera")
            return self._keep(HandMaskNode(name, hands=self._from(f"{name}.hands"),
                                           camera=cam.src if cam is not None else None))
        if kind in SEGMENT_PINS and segment_pin(name) is not None:
            # a segment's pin — the matte is the segment itself
            # (as `scene.depth` is the scene), each picture a node over it
            seg_name, which = segment_pin(name)
            seg = self.node(seg_name)
            if seg is None or which == "mask":
                return seg
            return self._keep(SegmentPin(name, which, segment=seg))
        if kind is not None and kind not in ("output", GROUND):
            self.g.dormant[name] = f"no {name} in this build"
        return None

    def _effect(self, name: str, kind: str) -> Node | None:
        """An effect instance's node, or its slot's (`effect` its effect's) —
        read through while its file is not in this build."""
        effect = name if kind == "effect" else (
            effect_of(name) if name in self.slot_names else None)
        if effect is None:
            self.g.dormant[name] = f"no {name} in this build"
            return None
        src = self._from(f"{name}.image")
        if effect not in self.have:
            self.g.dormant[name] = f"{name} — no {split_instance(effect)[0]} effect in this build"
            return src
        if kind == "effect" and effect_ports(name)[0] == FIELD:
            # a field maker; a generator takes no input
            takes = effect_ports(name)[1]
            if not runs_unfed(name) and src is None:
                self.g.dormant[name] = f"{name} is {FED_BY_NOTHING} here: {WIRE_ITS_INPUT}"
                return None
            return self._keep(FieldEffect(name, image=src if "image" in takes else None,
                                          node=self._unique(name)))
        if src is None and not runs_unfed(name):     # (a slot: its own answer)
            self.g.dormant[name] = f"{name} is {FED_BY_NOTHING} here: {WIRE_ITS_INPUT}"
            return None
        if kind == "slot":
            return self._keep(Slot(self._unique(name), effect, image=src))
        node = Effect(name, image=src, node=self._unique(name), placed="wire")
        node.laid_over = self.laid_over(name)
        return self._keep(node)

    def _end(self, src: Node) -> Shown:
        """Picture `src`'s one end."""
        got = self._ends.get(id(src))
        if got is not None:
            return got
        end = self._ends[id(src)] = Shown(f"shown({src.name})", image=src)
        self.ends.append(end)
        return end

    def _mute_hands(self, ports: list[dict], readers: list[Node]) -> None:
        """A window's hands mute inside a through chain.
        Each composite laying a hands layer `over` at the head of a window's
        picture chain (through its effects and slots) is told the windows
        it feeds (`Composite.mute_hands`): while every one of them has its
        hands muted, it lays nothing over — a mute, read per frame, not a
        rewire. A composite (or a node of its chain) anything else reads —
        the capture, a delay, another node — keeps its hands: a mute of one
        window cannot reach another's picture. The canvas is not such a
        reader: it shows the windows' end as it is, muted hands and all,
        and never switches a window's mute off."""
        # DEBT: canvas-shares-hands-mute
        chains: dict[int, tuple[Composite, set[int], set[int]]] = {}
        for i, p in enumerate(ports):
            n, mine = p["image"], set()
            # (a keyed node's `KeyNode` is part of its chain, as an effect)
            while isinstance(n, (Effect, KeyNode)):
                mine.add(id(n))
                n = n.inputs["image"]
            over = n.inputs["over"] if isinstance(n, Composite) else None
            if isinstance(over, KeyNode):            # (a keyed layer is still the hands')
                over = over.inputs["image"]
            if isinstance(n, Composite) and isinstance(over, HandsLayer):
                got = chains.setdefault(id(n), (n, set(), set()))
                got[1].add(i)
                got[2].update(mine)
        for comp, windows, mine in chains.values():
            inside = mine | {id(comp)}
            foreign = any(v is not None and id(v) in inside
                          for r in readers if id(r) not in mine and not isinstance(r, Shown)
                          for v in r.inputs.values())
            comp.mute_hands = () if foreign else tuple(sorted(windows))

    # ---- the frame

    def _under_channel(self, composite: str) -> str:
        """The channel wired straight into `composite`'s `under` ("" none, or
        a picture that is not a channel's own)."""
        w = self._one(f"{composite}.under")
        return w.src.partition(".")[2] if w is not None and _kind(w.src) == "channel" else ""

    def _by_name(self, name: str) -> bool:
        """Whether every reached wire out of channel `name` goes where the
        channel is read by its letter, never by a node: a pattern's `media` (`PatternNode.channel`) and, straight,
        a composite's `under` (the composite's own `MediaNode`) — so the reach
        makes no second, unread node of it."""
        outs = [w for w in self.wires if w.src == name]
        return bool(outs) and all((_kind(w.node) == PATTERN_KIND and w.port == "media")
                                  or (_kind(w.node) == "composite" and w.port == "under")
                                  for w in outs)

    def build(self) -> None:
        g = self.g
        for name in sorted(self.reached, key=_build_rank):
            if _kind(name) == "channel" and self._by_name(name):
                continue
            self.node(name)
        for w in self.closed:
            if w.src != GROUND:
                n = w.node.partition(".")[2]
                g.dormant[str(w)] = f"wire {w} — no output {n} this frame"
        # each delay's write, once every node is made (a loop
        # through a delay reads last frame's picture: no dependency)
        writes = []
        for d in [n for n in self.built if isinstance(n, Delay)]:
            src = self._from(f"{d.name}.image")
            if src is not None:
                writes.append(self._keep(DelayWrite(f"{d.name}(write)", d.name, image=src)))
        self._aux()
        self._fields()
        self._stacks()
        # the run: All outputs' picture back through its effects (what
        # `frame.fx_on` asks)
        run: list[Effect] = []
        n = self._from(f"{ALL_OUTPUTS}.image")
        while isinstance(n, Effect) and not isinstance(n, Slot) and n not in run:
            run.insert(0, n)
            n = n.inputs["image"]
        for e in run:
            e.placed = None
        g.run = tuple(e.effect for e in run)
        # each output's ports (`window_ports`): its own wire,
        # else All outputs' by the meta controller's bus cable while it stands
        # (`ground`, or nothing: nothing) — no other fallback
        ports = []
        for i in range(self.count):
            got = {}
            for p, w in window_ports(self.wires, i + 1, self.bus_cuts).items():
                got[p] = (self._taken(self.node(w.src), w)
                          if w is not None and w.src != GROUND else None)
            ports.append(got)
        layers = tuple(n for n in self.built if isinstance(n, HandsLayer))
        shown = [self._end(p["image"]) if p["image"] is not None else None for p in ports]
        # the canvas's own picture, an end like a window's (shared with one
        # showing the same): none wired, the page shows output 1's
        behind = self._from(f"{CANVAS}.image")
        canvas = Canvas(CANVAS, image=self._end(behind)) if behind is not None else None
        g.canvas_end = canvas.inputs["image"] if canvas is not None else None
        for end in self.ends:
            # (the users an end counts are settled through the layers'
            # pictures, `Output.settle`: the layers run first)
            end.after = layers
            end.chained = any(e.effect in g.run for e in _effects_of(end.inputs["image"]))
        outputs = []
        # (each delay's write, so a walk back through a delay finds its picture)
        writes_of = {w.delay: w for w in [*self.built, *writes] if isinstance(w, DelayWrite)}
        for i, (p, end) in enumerate(zip(ports, shown)):
            # the hands laid on as their layer says (`laid`, its
            # hands entry's), depth-aware against the wire into `depth`
            outputs.append(Output(f"output.{i + 1}", i,
                                  blend=_laid_of(p["hands"], writes_of), image=end,
                                  hands=p["hands"], readout=p["guide"],
                                  depth=p[DEPTH_PORT] if p["hands"] is not None else None))
        # a hands layer laid depth-aware anywhere — at an output (its `laid`) or by a depth composite — is
        # "in the world": drawn through the scene's eye, so its depth and the
        # scene's describe one projection; any other keeps the reference eye
        for node in [*self.built, *outputs]:
            if isinstance(node, Composite) and node.blend == "depth":
                for layer in layers_behind(node.inputs["over"], writes_of):
                    layer.depth_laid = True
        set_seen_through(self.built, outputs, writes_of)
        self._mute_hands(ports, [*self.built, *self.ends, *writes])
        # into the graph in the frame's order: the frame's own nodes, the
        # run, each through's composite and slots, the capture's picture,
        # the ends, the writes, the capture, the outputs
        roots: list[Node | None] = [*(n for n in self.built if isinstance(n, PointCloud)),
                                    *sorted((n for n in self.built if isinstance(n, PatternNode)),
                                            key=_number_order),
                                    *sorted((n for n in self.built if isinstance(n, Shape)),
                                            key=_number_order)]
        roots += [n for n in self.built if isinstance(n, Hands)]
        # (each scene, by number, then its cover)
        for scene in sorted((n for n in self.built if isinstance(n, Scene)), key=_number_order):
            roots += [scene, self.covers.get(scene.name)]
        roots += [n for n in self.built if isinstance(n, MediaNode) and n.alpha_of]
        roots += [*layers, *(n for n in self.built if isinstance(n, Readout))]
        # (each end right after its chain: an effect placed into an output
        # sits after it, `Graph.insert`)
        head = self._from(f"{ALL_OUTPUTS}.image")
        roots += [*run, self._ends.get(id(head)) if head is not None else None]
        for end in shown:
            if end is not None and _through_chain(end.inputs["image"]):
                roots += [*_effects_of(end.inputs["image"]), end]
        roots += [*self.ends, *writes, *outputs, canvas, *self.built]
        seen: set[int] = set()

        def add(node: Node | None) -> None:
            if node is None or id(node) in seen:
                return
            seen.add(id(node))
            for d in node.deps():
                add(d)
            g.add(node)

        for node in roots:
            add(node)
        self._split(layers)
        g.placed_names = frozenset(
            n.effect for n in g.nodes.values() if isinstance(n, Effect) and n.placed)
        g.relink()

    def _aux(self) -> None:
        """Each aux wire on its effect's or copy's `aux` port: a
        source the effect feeds (a loop) is dormant, in words."""
        for w in self.wires:
            if w.port != AUX or _kind(w.node) not in ("effect", "slot"):
                continue
            target, src = self.made.get(w.node), self._taken(self.node(w.src), w)
            if isinstance(target, KeyNode):          # keyed, its aux is the effect's
                target = target.inputs["image"]
            if not isinstance(target, Effect) or target not in self.built or src is None:
                continue
            if src is target or id(target) in _upstream(src):
                self.g.dormant[str(w)] = f"wire {w} — {w.node} feeds {w.src}: that makes a loop"
                continue
            target.inputs[AUX] = src

    def _fields(self) -> None:
        """Each wire into an effect's `field` port on that port — a source the
        effect feeds (a loop) is dormant, in words, as an aux's. And each into
        a knob's field port, with its depth."""
        for w in self.wires:
            if _kind(w.node) not in ("effect", "slot") or (
                    w.port != FIELD_PORT and not is_knob_port(w.node, _kind(w.node), w.port)):
                continue
            target, src = self.made.get(w.node), self._taken(self.node(w.src), w)
            if isinstance(target, KeyNode):          # keyed, its field is the effect's
                target = target.inputs["image"]
            if (not isinstance(target, Effect) or target not in self.built or src is None
                    or (w.port == FIELD_PORT and FIELD_PORT not in target.INPUTS)):
                continue
            if src is target or id(target) in _upstream(src):
                self.g.dormant[str(w)] = f"wire {w} — {w.node} feeds {w.src}: that makes a loop"
                continue
            target.inputs[w.port] = src
            if w.port != FIELD_PORT:
                target.depths[w.port] = w.depth
        # a slot is its effect on another picture, its knobs the effect's —
        # so the fields wired into those knobs too, where the slot has none
        # of its own: read off the effect's wires, built or not (a slot may
        # run with its effect unfed), and a field the slot itself feeds is
        # dormant, in words, as a wire's loop is
        for name, node in list(self.made.items()):
            if _kind(name) != "slot":
                continue
            if isinstance(node, KeyNode):
                node = node.inputs["image"]
            if not isinstance(node, Effect) or node not in self.built:
                continue
            owner = effect_of(name)
            for w in getattr(self.wiring, "wires", ()):     # (the effect's, reached or not)
                if w.src not in self.reached:
                    continue
                if (w.node != owner or w.port == FIELD_PORT or w.port in node.depths
                        or not is_knob_port(w.node, _kind(w.node), w.port)):
                    continue
                src = self._taken(self.node(w.src), w)
                if src is None:
                    continue
                if src is node or id(node) in _upstream(src):
                    self.g.dormant[f"{w} → {name}"] = (
                        f"wire {w} — {name} reads it as its effect's, and feeds {w.src}: "
                        "that makes a loop")
                    continue
                node.inputs[w.port] = src
                node.depths[w.port] = w.depth

    def _stacks(self) -> None:
        """Each wire into an effect's `stack` port on that port —
        a delay, read as the frames it keeps. A delay feeds no loop: what it
        holds was written frames ago."""
        for w in self.wires:
            if w.port != STACK_PORT or _kind(w.node) not in ("effect", "slot"):
                continue
            target, src = self.made.get(w.node), self.node(w.src)
            if isinstance(target, KeyNode):          # keyed, its stack is the effect's
                target = target.inputs["image"]
            if isinstance(src, KeyNode):             # a keyed delay keeps its stack under
                src = src.inputs["image"]            # its key
            if (not isinstance(target, Effect) or target not in self.built
                    or STACK_PORT not in target.INPUTS or not isinstance(src, Delay)):
                continue
            target.inputs[STACK_PORT] = src
            src.read_as_stack = True

    def _split(self, layers: tuple[HandsLayer, ...]) -> None:
        """How each layer splits its guide out (`HandsLayer.split`): always
        while its hands are also in the scene or an effect reads the layer
        (the guide is never folded), else while an effect it reaches is
        live (the slots a through output wires)."""
        readers: dict[int, list[Node]] = {}
        for c in self.g.nodes.values():
            for src in c.inputs.values():
                if src is not None:
                    readers.setdefault(id(src), []).append(c)
        # (the hands in any scene)
        held = {id(g) for sc in self.built if isinstance(sc, Scene) for g in sc.geometries()}
        for layer in layers:
            on = any(isinstance(c, Effect) and not isinstance(c, Slot)
                     and c.inputs.get("image") is layer for c in readers.get(id(layer), ()))
            if id(layer.inputs["geometry"]) in held or on:
                layer.readout = "always"
                continue
            down: list[str] = []
            todo, seen = [layer], set()
            while todo:
                n = todo.pop()
                for c in readers.get(id(n), ()):
                    # (past an end an effect folds an output's picture: not
                    # the layer bent before it: `into` never splits it)
                    if id(c) in seen or isinstance(c, (Output, DelayWrite, Shown)):
                        continue
                    seen.add(id(c))
                    if isinstance(c, Effect) and c.effect not in down:
                        down.append(c.effect)
                    todo.append(c)
            layer.readout = "downstream"
            layer.downstream = tuple(down)


# ---------------------------------------------------------------- the proof

def _sig_class(n: Node) -> str:
    """A node's class in `signature`: a slot is the effect it draws again."""
    return "Effect" if isinstance(n, Slot) else type(n).__name__


def _sig_what(n: Node) -> Any:
    """Which one of its class a node is, past its name: an
    effect's instance, a channel's letter, a hands node's (its layer's,
    its guide's) instance, a look-back frame's index."""
    if isinstance(n, Effect):
        return n.effect
    if isinstance(n, (MediaNode, PatternNode)):
        return getattr(n, "channel", None)
    if isinstance(n, Hands):
        return split_instance(n.name)[1]
    if isinstance(n, (HandsLayer, Readout)):
        # (named `hands.2.layer`: the instance of its hands)
        return split_instance(hands_of(n.name))[1]
    return None


def _sig_chain(n: Node | None, depth: int = 0) -> tuple | None:
    """`n`'s picture back to its sources, as (class, which, ((port, what it
    reads), …)) over every port that is wired — an effect's `image` and
    `aux`, a switch's `inN`, a composite's `under`, `over` and `depth`, the
    look-back's `cover` and `occluder`, the scene's geometry (every port,
    named); an end (`Shown`) is passed through, so its name never counts."""
    while isinstance(n, Shown):
        n = n.inputs.get("image")
    if n is None or depth > 64:
        return None
    ins = tuple((p, _sig_chain(v, depth + 1)) for p, v in sorted(n.inputs.items())
                if v is not None)
    return (_sig_class(n), _sig_what(n), ins)


def _live_nodes(g: Graph) -> set[int]:
    """The nodes an output, the capture or a delay's write reads (through
    their inputs, the faces' pattern too): what the frame can show."""
    todo = [n for n in g.order if isinstance(n, (Output, DelayWrite))]
    seen: set[int] = set()
    while todo:
        n = todo.pop()
        if id(n) in seen:
            continue
        seen.add(id(n))
        todo += [v for v in n.inputs.values() if v is not None]
    return seen


def signature(g: Graph) -> tuple:
    """What a graph shows, node for node: per output, (its index, its
    picture's chain, its hands', its guide's, its blend, its depth's, and a
    fixed None slot that keeps the recorded signatures' shape); then every node the frame can show (`_live_nodes`) in
    the graph's order but the outputs and the ends (`Shown`), each (class, which, the ports wired).
    Names never count — `fx` and `shown(lookback)` are one end — and a
    slot counts as the `Effect` it draws again. A chain follows every wired
    port by name, and "which" is past the effect (`_sig_what`: a channel's
    letter, a hands node's instance); last, each sink no output shows — the
    capture, each delay's write — by the chain of what it reads."""
    outs = []
    for out in g.outputs:
        outs.append((out.index, _sig_chain(out.inputs["image"]),
                     _sig_chain(out.inputs["hands"]), _sig_chain(out.inputs["readout"]),
                     out.blend, _sig_chain(out.inputs["depth"]), None))
    live = _live_nodes(g)
    order = tuple((_sig_class(n), _sig_what(n),
                   tuple(sorted(k for k, v in n.inputs.items() if v is not None)))
                  for n in g.order
                  if id(n) in live and not isinstance(n, (Output, Shown)))
    # (the sinks no output shows — what the look-back records and what each
    # delay writes — by what they read, port by port)
    sinks = tuple((_sig_class(n), getattr(n, "delay", None),
                   tuple((p, _sig_chain(v)) for p, v in sorted(n.inputs.items())
                         if v is not None))
                  for n in g.order if isinstance(n, DelayWrite))
    return (*outs, order, sinks)
