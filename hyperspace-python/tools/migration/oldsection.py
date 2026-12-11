"""The graph section in the words before today's frame, read for the migration.

`graph.read_graph` reads only a wired frame in today's words. The sections
an older file holds are read here, by the one-way migration
(`graphmigrate`) that rewrites them:

- an unwired section (no `"frame": "wired"`): the old ids (`ghost`,
  `hands` for the hands' layer, `readout`, `history`, `media.<c>`:
  `NEW_IDS`), the `history` entry and its `holds` (`HistoryAt`), the
  hands' `into`, an effect placed `after` / `into` a node (`PLACE_KEYS`),
  the run from `frame` into `fx.image`, and the wires a placement would
  write short (`split_wires`), read as the `OldWiring` they drew
  (`OldSpec.wiring`);
- a wired frame older than today's: its look-back (`{"kind":
  "lookback"}`, `lookback.capture`, the ring's `echo.<k>` and
  `lookback.echo.<k>`: `LookbackAt`, `EchoAt`), its placements (`read`
  with `placements`), and an old id said in it;
- in either, an old `{"kind": "dream"}` entry (the dream effect's,
  `old_dream`) and a `copy` entry (refused: `slots_of_copies` makes it a
  slot before the section is read).

`read` takes a section of either frame and returns an `OldSpec`, a
`graph.GraphSpec` with the history's word beside it, refusing in words
(`graph.GraphError`) what not even the old words say. Nothing under
`hyperspace/` imports this module.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any, ClassVar

from hyperspace import graph as G
from hyperspace.graph import (
    _INSTANCE,
    _PICTURE_PORTS,
    _PLACE_EFFECT,
    ALL_OUTPUTS,
    AUX,
    BLENDS,
    BODYMASK_TAKES_CLOUD,
    DEPTH_PORT,
    DEPTH_TAKES,
    FIELD,
    FRAME_KEY,
    FRAME_VALUE,
    GEOMETRY,
    GEOMETRY_INTO_SCENE,
    GONE_IN_A_WIRED_FRAME,
    GROUND,
    GROUND_ONLY_INTO_OUTPUTS,
    HANDMASK_TAKES_HANDS,
    IMAGE,
    KEY_NOT_A_NODE,
    KEYS_KEY,
    KNOB_FIELDS_MOST,
    LAYER_TAKES_HANDS,
    LOOP_FACES,
    LOOP_PLAIN,
    MASK,
    PICTURE_INTO_FIELD,
    PICTURE_INTO_MASK,
    PIN_WORDS,
    PORT_NAMES,
    SEGMENT_IS_ITS_PINS,
    SEGMENT_PINS,
    SLOT_NOT_DECLARED,
    STACK,
    STACK_IS_A_DELAYS,
    SWITCH_PORTS,
    TYPE_WORDS,
    WIRE_DEPTH,
    WIRE_DEPTH_IS_A_KNOBS,
    WIRE_KEYS,
    WIRED_FRAME,
    WIRED_FROM_WORDS,
    WIRED_TO_WORDS,
    CloudAt,
    CompositeAt,
    EffectAt,
    GraphError,
    GraphSpec,
    HandsAt,
    SlotAt,
    Wire,
    _entry_keys,
    _FrameAt,
    _fx,
    _hops,
    _instance,
    _loop_path,
    effect_of,
    hands_of,
    instance_name,
    is_many_port,
    knob_refusal,
    scene_pin,
    segment_pin,
    split_instance,
    wired_hands_name,
)

# ---------------------------------------------------------------- the old words

# the old look-back's ring: an echo a migration reads names 1 … 32
OLD_ECHOES = 32
# what a live frame said of a look-back or an echo pin, which a wired frame
# read without `placements` still says
LOOKBACK_RETIRED = ("the look-back is retired: a saved one opens as a delay, a trail "
                    "and cuts; its echoes as reads")
# the look-back and its ring as an old wired frame names them: its
# instances (`lookback`, `lookback.2` …), its echo pins (`lookback.echo.3`,
# `lookback.2.echo.1`), and the ring's frames as nodes of their own (`echo.3`)
LOOKBACK = "lookback"
# the shape node's and the faces pattern node's names in a wired frame
# before they were `shape.1` and `pattern.1`
OLD_SHAPE = "shape"
OLD_PATTERN = "pattern"
_LOOKBACK = re.compile(rf"lookback(?:\.{_INSTANCE})?")
_ECHO_PIN = re.compile(rf"(lookback(?:\.{_INSTANCE})?)\.echo\.([1-9][0-9]*)")
_ECHO = re.compile(r"echo\.[1-9][0-9]*")
# what the old history captured: the scene, or the scene with the hands'
# layer laid on (with the hands inside the scene, the scene holds them already)
HISTORY_OF = ("scene", "scene+hands")
# where an old frame drew the hands geometry: its own layer, laid on at the
# outputs or before the effects, or inside the scene
HANDS_IN = ("layer", "scene")
# how an old entry drew a hands node: solid, or its parts' edges
OLD_DRAWS = ("solid", "lines")
# the channels an old file's `media.<c>` names (`NEW_IDS`): its eight
OLD_CHANNELS = "abcdefgh"
# an old wired frame's kinds beyond today's: its look-back is a frame kind,
# its echoes declared by entries; what a look-back makes and takes, and what
# its frames are (a ring's read, no input). A look-back records `capture` in
# a frame of the oldest wired words (`split_lookback` rewrites it)
# an old wired frame's hands layer, `hands.<n>.layer`: the hands drawn
# alone, which `handsnodes` makes a scene of their own
OLD_LAYER = "layer"
_OLD_LAYER_W = re.compile(r"hands\.[1-9][0-9]*\.layer")
FRAME_KINDS = (*G.FRAME_KINDS, OLD_LAYER, LOOKBACK)
NUMBERED_FRAME_KINDS = (*G.NUMBERED_FRAME_KINDS, LOOKBACK)
DECLARED = (*G.DECLARED, OLD_LAYER, "echo", LOOKBACK)
SINK_PORTS = (*G.SINK_PORTS, "lookback.capture")
# the kinds whose input ports end a path in an unwired section — what a
# picture is for (`reaches`)
SINKS = ("output", "fx", "shape", "pattern", "backdrop", "history")
# an unwired section's backdrop: `backdrop.image` the picture laid under the
# scene; it makes nothing to wire on. A wired frame's is a composite before
# any reader here sees it (`backdrops.section`, `graphmigrate.forward`)
BACKDROP = "backdrop"
# the old table: what each kind of node of an unwired section makes, and the
# ports a wire may go into (port → type). The scene's and a layer's
# geometry ports and the history's mask port are typed so a wire can be
# said refused: a hands node's place is its `into`, the cover the history's own
WIRE_MAKES = {"scene": IMAGE, "history": IMAGE, "layer": IMAGE, "effect": IMAGE,
              "composite": IMAGE, "ghost": GEOMETRY, "cover": MASK, "output": None,
              "media": IMAGE, "frame": IMAGE, "pattern": IMAGE, "switch": IMAGE,
              "fx": None, "shape": None, "delay": IMAGE, "resize": IMAGE, "echo": IMAGE,
              BACKDROP: None}
WIRE_TAKES: dict[str, dict[str, str]] = {
    "output": {"image": IMAGE, "hands": IMAGE, "readout": IMAGE},
    "history": {"image": IMAGE, "cover": MASK},
    "effect": {"image": IMAGE, "aux": IMAGE},
    "composite": {"under": IMAGE, "over": IMAGE},
    "scene": {"geometry": GEOMETRY},
    "layer": {"geometry": GEOMETRY},
    "ghost": {}, "cover": {}, "media": {}, "frame": {},
    "fx": {"image": IMAGE}, "pattern": {"media": IMAGE}, "shape": {"faces": IMAGE},
    "switch": {p: IMAGE for p in SWITCH_PORTS},
    "delay": {"image": IMAGE}, "resize": {"image": IMAGE}, "echo": {},
    BACKDROP: {"image": IMAGE},
}
# a node that takes a picture and puts it outside the graph makes none
NO_SOURCE = ("output", "fx", "shape", BACKDROP)
WIRE_FROM_WORDS = ("scene, hands …, history, frame, pattern, an effect, a composite, "
                   "a switch, a delay, a resize, echo.1 … or a channel (media.a …)")
WIRE_TO_WORDS = ("output.1 … (image, hands, readout), history.image, fx.image, "
                 "shape.faces, backdrop.image, pattern.media, an effect's image or aux, "
                 "a composite's under / over, a switch's in1 … in8, or a delay's or a "
                 "resize's image")
_LAYER = re.compile(rf"hands(?:\.{_INSTANCE})?")
_GHOST = re.compile(rf"ghost(?:\.{_INSTANCE})?")
_OUTPUT = re.compile(r"output\.[1-9][0-9]*")
_MEDIA = re.compile(rf"media\.[{OLD_CHANNELS}]")
_NUMBERED = re.compile(r"(composite|switch|delay|resize)\.[1-9][0-9]*")
WIRED_MAKES = {**G.WIRED_MAKES, OLD_LAYER: IMAGE, LOOKBACK: IMAGE, "echo": IMAGE}
WIRED_TAKES = {**G.WIRED_TAKES,
               OLD_LAYER: {"hands": GEOMETRY},
               # an old output's four ports: its picture, the hands laid
               # over it, their guide, and the scene's depth for a layer
               # laid depth-aware (`outputports` makes them composites)
               "output": {"image": IMAGE, "hands": IMAGE, "guide": IMAGE, "depth": IMAGE},
               LOOKBACK: {"image": IMAGE, "occluder": IMAGE, "cover": MASK},
               "echo": {}}


@dataclass(frozen=True)
class OldHandsAt(HandsAt):
    """A hands node of an old section: `graph.HandsAt`, where the old
    frame drew it (`into`: `HANDS_IN`) and how (`draw`: `OLD_DRAWS`, its
    entry's, which `handsnodes` makes the node's param)."""

    into: str = "layer"
    draw: str = "solid"

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.into not in HANDS_IN:
            raise ValueError(f"hands {self.n} into {self.into!r}: one of {', '.join(HANDS_IN)}")
        if self.draw not in OLD_DRAWS:
            raise ValueError(f"hands {self.n} draw {self.draw!r}: one of {', '.join(OLD_DRAWS)}")

    def live(self) -> HandsAt:
        """The hands node as a wired frame holds it."""
        return HandsAt(self.n)


@dataclass(frozen=True)
class PlacedAt(EffectAt):
    """An effect instance of an old section, perhaps placed: `after` a node
    — on that node's output, every consumer of its picture reading the
    effect instead — or `into` one — on that node's `image` input alone
    (`output.<n>`: that output's picture) — one of the two, never both.
    The migration writes a placement as the wires it stands for
    (`graphmigrate.placed_wires`)."""

    after: str | None = None
    into: str | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.after is not None and self.into is not None:
            raise ValueError(f"{self.file} after {self.after!r} and into {self.into!r} at "
                             "once — one of the two")
        for key, where in (("after", self.after), ("into", self.into)):
            if where is not None and not isinstance(where, str):
                raise ValueError(f"{self.name} {key} {where!r}: a node's name")

    @property
    def placed(self) -> bool:
        return self.after is not None or self.into is not None

    @property
    def where(self) -> tuple[str, str] | None:
        """("after" | "into", the node's name), or None: where its wires
        put it."""
        if self.after is not None:
            return "after", self.after
        if self.into is not None:
            return "into", self.into
        return None

    def unplaced(self) -> PlacedAt | None:
        """This instance at the default placement: where its wires put
        it (None for instance 1 with one slot: a placement refused leaves
        the file where its wires put it)."""
        if self.n >= 2 or self.slots > 1:
            return PlacedAt(self.file, self.n, slots=self.slots)
        return None

    def live(self) -> EffectAt:
        """The instance as a wired frame holds it (no placement)."""
        return EffectAt(self.file, self.n, slots=self.slots)


def _placed(e: EffectAt) -> bool:
    return bool(getattr(e, "placed", False))


def _where(e: EffectAt) -> tuple[str, str] | None:
    return getattr(e, "where", None)


@dataclass(frozen=True)
class OldWiring:
    """What an old section draws, read (`OldSpec.wiring`), or what a meta
    controller, a tool or a test hands the migration as the words before
    the wired frame (`graphmigrate.wired_of`). A wired one (`wired`) is
    `live()` once no effect is placed.

    `hands`: every hands node (`OldHandsAt`), by instance; in the old words
    hands 1 is there with none given (`nodes`), and one hands node makes
    the layer: the one `into` "layer", else the first. `blend` is how that
    layer is laid on. `history`: what the history captures (`HISTORY_OF`).

    `placed`: the effect instances placed after or into a node
    (`PlacedAt`), in section order. `wires`: the wires the old graph built
    as edges (`split_wires`: those `placed` would write short are in
    `placed`). `backdrop`: the channel an old section laid under the scene
    ("" none), and `backdrop_history`, whether the capture takes it with
    the scene. `run`: the effects wired from `frame` into `fx.image`, in
    wire order (`()` the empty run, None no run at all)."""

    hands: tuple[HandsAt, ...] = ()
    blend: str = "over"
    history: str = "scene"
    placed: tuple[PlacedAt, ...] = ()
    wires: tuple[Wire, ...] = ()
    composites: tuple[CompositeAt, ...] = ()
    backdrop: str = ""
    backdrop_history: bool = False
    run: tuple[str, ...] | None = None
    wired: bool = False
    slots: tuple[SlotAt, ...] = ()
    laid_on: int = 1
    keys: tuple[str, ...] = ()
    clouds: tuple[CloudAt, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.backdrop, str) or (
                self.backdrop and (len(self.backdrop) != 1
                                   or self.backdrop not in G.MEDIA_CHANNELS)):
            raise ValueError(f"wiring backdrop {self.backdrop!r}: '' or a channel's "
                             "letter, a to z")
        if not isinstance(self.backdrop_history, bool):
            raise ValueError(  # noqa: TRY004 — the wiring's one error type, as its other checks
                f"wiring backdrop_history {self.backdrop_history!r}: true or false")
        names = [getattr(e, "name", None) for e in self.placed]
        if (any(not isinstance(e, PlacedAt) or not e.placed for e in self.placed)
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
        layers = [h for h in self.nodes() if _into(h) == "layer"]
        if len(layers) > 1 and not self.wired:
            raise ValueError("wiring: one hands node makes the layer, not "
                             + " and ".join(wired_hands_name(h.n) for h in layers))

    def nodes(self) -> list[HandsAt]:
        """Every hands node, by instance. An unwired one with none given
        holds hands 1, drawn as a layer, as every old frame did."""
        if not self.hands and not self.wired:
            return [OldHandsAt(1)]
        return sorted(self.hands, key=lambda h: h.n)

    def layer_node(self) -> HandsAt | None:
        """The hands node whose layer the outputs lay on in the old words:
        the one drawn `into` "layer", else the first; None with no hands node."""
        nodes = self.nodes()
        return next((h for h in nodes if _into(h) == "layer"), nodes[0] if nodes else None)

    def in_scene(self) -> list[HandsAt]:
        """The hands nodes drawn inside the scene, in instance order."""
        return [h for h in self.nodes() if _into(h) == "scene"]

    def live(self) -> G.Wiring:
        """A wired one as the `graph.Wiring` the renderer takes."""
        if not self.wired or self.placed:
            raise ValueError("an unwired or placed wiring is the words before the wired "
                             "frame: wire it by the migration (graphmigrate.wired_wiring)")
        return G.Wiring(hands=tuple(HandsAt(h.n) for h in self.hands),
                        wires=self.wires, composites=self.composites,
                        slots=self.slots, keys=self.keys, clouds=self.clouds)


def _into(h: HandsAt) -> str:
    return getattr(h, "into", "layer")


def wire_node_kind(name: Any, wired: bool = False) -> str | None:
    """What kind of node a wire's name is in an old section, or None.
    Unwired: the old table (`graph.wire_node_kind`). `wired`: today's
    kinds, the shape and the faces pattern under their old names (`shape`,
    `pattern`, as an old wired frame names them), and the look-back's (`lookback`, its echo pins, the ring's
    `echo.<k>`), with an old id (`new_id(name) != name`: `ghost`,
    `history`, `readout` …) no node."""
    if not isinstance(name, str):
        return None
    if not wired:
        return _old_kind(name)
    if name == LOOKBACK:
        return LOOKBACK
    if name == OLD_SHAPE:
        return "shape"
    if name == OLD_PATTERN:
        return "pattern"
    if _OLD_LAYER_W.fullmatch(name):
        return OLD_LAYER
    for kind, pat in (("echo", _ECHO_PIN), ("echo", _ECHO), (LOOKBACK, _LOOKBACK)):
        if pat.fullmatch(name):
            return kind
    got = G.wire_node_kind(name)
    if got == "effect" and new_id(name) != name:
        return None
    return got


def _old_kind(name: str) -> str | None:
    """An unwired section's kind of `name`, by the old table (`WIRE_MAKES`)."""
    if name in ("scene", "history", "cover", "frame", "fx", "pattern", "shape", BACKDROP):
        return name
    m = _NUMBERED.fullmatch(name)
    if m:
        return m.group(1)
    for kind, pat in (("layer", _LAYER), ("ghost", _GHOST), ("output", _OUTPUT),
                      ("media", _MEDIA), ("echo", _ECHO)):
        if pat.fullmatch(name):
            return kind
    if _PLACE_EFFECT.fullmatch(name):
        return "effect"
    return None


def is_aux(w: Wire) -> bool:
    """Whether wire `w` of an unwired section goes into an effect's `aux`
    port: an input beside the picture, never a placement."""
    return w.port == AUX and _old_kind(w.node) == "effect"


def run_of(spec: GraphSpec, head: str = "frame", end: str = "fx.image") -> tuple[str, ...]:
    """The effects an unwired section wires one after another from `head`
    to the input `end`, in order (`frame → acid → wobble → fx.image`);
    `()` with no such path."""
    wires = [w for w in spec.wires if not is_aux(w)]
    run: list[str] = []
    src = next((w.src for w in wires if w.dst == end), None)
    while src is not None and src != head:
        if _old_kind(src) != "effect" or src in run:
            return ()
        run.insert(0, src)
        src = next((w.src for w in wires if w.dst == f"{src}.image"), None)
    return tuple(run) if src == head else ()


def run_back(spec: GraphSpec, end: str) -> tuple[str, ...]:
    """`graph.run_back` of an old section, wired or not: the effects wired
    one after another into input `end`, first first."""
    kind = G.wire_node_kind if getattr(spec, "wired", True) else _old_kind
    wires = [w for w in spec.wires if not is_aux(w)]
    run: list[str] = []
    src = next((w.src for w in wires if w.dst == end), None)
    while src is not None and kind(src) == "effect" and src not in run:
        run.insert(0, src)
        src = next((w.src for w in wires if w.dst == f"{src}.image"), None)
    return tuple(run)


def wired_kind(name: str | None) -> str | None:
    """The kind of node `name` is in an old wired frame, None for no name."""
    return wire_node_kind(name, wired=True) if name is not None else None


def _kind(name: str) -> str | None:
    return wire_node_kind(name, wired=True)


def split_slot(name: str) -> tuple[str, int]:
    """An old wired frame's effect wire name → (its effect node, its slot):
    `acid.1.slot.2` → ("acid.1", 2), `acid.1` → ("acid.1", 1) — the
    effect itself was its first slot (`slotids` names it `acid.1.slot.1`)."""
    got = G.slot_of(name)
    return got if got is not None else (name, 1)


def takes_of(node: str, kind: str | None) -> dict[str, str]:
    """`graph.takes_of` in an old wired frame's words, and the look-back's
    and an echo's ports: the effect node was its first slot, so it took
    its file's picture ports and its knobs; a slot past it took `image`
    and `aux`, and a picture effect's its file's ports too."""
    if kind == "effect":
        return G.effect_ports(node)[1]
    if kind == "slot":
        base = {"image": IMAGE, "aux": IMAGE}
        made, takes = G.effect_ports(effect_of(node))
        return {**base, **takes} if made == IMAGE else base
    if kind in (LOOKBACK, "echo", "output", OLD_LAYER):
        return WIRED_TAKES[kind]
    return G.takes_of(node, kind)


def is_knob_port(node: str, kind: str | None, port: str) -> bool:
    """`graph.is_knob_port` in an old wired frame's words: an effect's or
    its slot's knob that takes a field."""
    if kind not in ("effect", "slot"):
        return False
    return port not in PORT_NAMES and takes_of(node, kind).get(port) == FIELD


def makes_of(node: str, kind: str | None) -> str | None:
    """`graph.makes_of` in an old wired frame's words (the effect node was
    its first slot: its file's picture or field; a slot past it a
    picture), and what the look-back and an echo make."""
    if kind == "effect":
        return G.effect_ports(node)[0]
    if kind == "slot":
        return IMAGE
    if kind in (LOOKBACK, "echo", OLD_LAYER):
        return WIRED_MAKES[kind]
    return G.makes_of(node, kind)


def pin_node(name: Any) -> str | None:
    """`graph.pin_node`, and a look-back's echo pin's look-back
    (`lookback.2.echo.3` → `lookback.2`)."""
    m = _ECHO_PIN.fullmatch(name) if isinstance(name, str) else None
    return m.group(1) if m is not None else G.pin_node(name)


# ---------------------------------------------------------------- the old ids


def hands_name(n: int) -> str:
    """The n-th hands geometry node's old id — its params' prefix by the
    naming rule (ENGINEERING §2): `ghost`, `ghost.2`, … (the node is
    `hands`, `hands.2` …, `wired_hands_name`)"""
    return "ghost" if n == 1 else f"ghost.{n}"


def layer_name(n: int) -> str:
    """The old id of the hands' layer drawn from the n-th hands node:
    `hands`, `hands.2`, … (the wired frame's: `hands.layer`, `wired_layer_name`)"""
    return "hands" if n == 1 else f"hands.{n}"



# old wire name → new, for whole names and `after` / `into` values; `<n>` an
# instance from 2 (an output's from 1), `<c>` a channel letter. The entry kind
# `history` is `lookback` likewise. Every other id is unchanged: `shape`,
# `scene`, `pattern`, `backdrop`, `output.<n>`, effects, `composite`,
# `switch`, `delay`, `resize`, `echo.<k>`, `dream`
NEW_IDS = {
    "ghost": "hands.1", "ghost.<n>": "hands.<n>",
    "hands": "hands.1.layer", "hands.<n>": "hands.<n>.layer",
    "readout": "hands.1.guide", "readout.<n>": "hands.<n>.guide",
    "history": "lookback",
    "media.<c>": "channel.<c>",
    "output.<n>.readout": "output.<n>.guide",
}
OLD_IDS = {new: old for old, new in NEW_IDS.items()}


def _id_pattern(template: str) -> re.Pattern:
    """`NEW_IDS`' template as a pattern: `<n>` an instance (an output's from
    1, a hands node's from 2), `<c>` a channel."""
    n = r"[1-9][0-9]*" if template.startswith("output.") else _INSTANCE
    out = re.escape(template).replace(re.escape("<n>"), f"(?P<n>{n})")
    return re.compile(out.replace(re.escape("<c>"), f"(?P<c>[{OLD_CHANNELS}])"))


_NEW_MAP = [(_id_pattern(src), dst) for src, dst in NEW_IDS.items()]
_OLD_MAP = [(_id_pattern(src), dst) for src, dst in OLD_IDS.items()]


def _mapped(name: Any, table: list[tuple[re.Pattern, str]]) -> Any:
    if not isinstance(name, str):
        return name
    for pat, dst in table:
        got = pat.fullmatch(name)
        if got is not None:
            return dst.replace("<n>", got.groupdict().get("n") or "").replace(
                "<c>", got.groupdict().get("c") or "")
    return name


def new_id(name: Any) -> Any:
    """Old wire name → its new id (`ghost.2` → `hands.2`, `hands` →
    `hands.1.layer`, `media.c` → `channel.c`, `output.2.readout` →
    `output.2.guide`); a name not in `NEW_IDS` is itself."""
    return _mapped(name, _NEW_MAP)


def old_id(name: Any) -> Any:
    """New id → the old wire name it was (`OLD_IDS`, `new_id`'s inverse);
    a name not in the table is itself."""
    return _mapped(name, _OLD_MAP)


def is_old_cloud_wire(w: Wire) -> bool:
    """Whether `w` is a cloud's wire into the scene as the meta controller
    owned it in a file older than `/13` (one per listed cloud device, cut in
    a loadable patch's ``bus``) — read only to migrate such a file
    (`graphmigrate.thirteen`): a cloud's wire is the patch's own."""
    head, _, n = w.src.partition(".")
    return (w.dst == "scene.geometry" and head == "cloud"
            and (not n or (n.isdecimal() and int(n) >= 2)))


# ---------------------------------------------------------------- the old entries


PLACE_KEYS = ("after", "into")
# (and the new ids a wired frame places on — `lookback`, the layers
# `hands.layer`, `hands.<n>.layer`)
_PLACE_NODE = re.compile(rf"scene|history|lookback|hands(?:\.{_INSTANCE})?(?:\.layer)?"
                         r"|output\.[1-9][0-9]*")


PLACE_WORDS = {"after": "scene, hands, hands.2 …, history, output.1 …, or an effect",
               "into": "history, output.1 …, or an effect"}



def placement_error(effect: str, key: str, where: Any,
                    effects: set[str] | frozenset[str] | None = None) -> str | None:
    """Why effect instance `effect` cannot sit `key` ("after" / "into")
    `where`, in words — None when it can. `effects`: the
    effect instance names this build knows (None: any well-formed name).
    `into` takes the image input of the history, an output or an effect:
    the scene's and a hands' layer's inputs are geometry, so those two
    take `after`. `after output.<n>` is that output's picture, as `into`."""
    if not isinstance(where, str):
        return (f"{effect} {key} {where!r} — a node's name in quotes: this build places "
                f"{key} {PLACE_WORDS[key]}")
    if where == effect:
        return f"{effect} {key} {where!r} — an effect cannot sit {key} itself"
    if _PLACE_NODE.fullmatch(where):
        if key == "into" and (where == "scene" or where.startswith("hands")):
            return (f"{effect} into {where!r} — its inputs are geometry, not a picture: "
                    f"after {where!r} folds its picture")
        return None
    if _PLACE_EFFECT.fullmatch(where) and (effects is None or where in effects):
        return None
    return f"{effect} {key} {where!r} — this build places {key} {PLACE_WORDS[key]}"



def placement_loops(placed) -> dict[str, str]:
    """The placed effects (`PlacedAt`s) whose placement makes a loop —
    each sits after or into another placed effect that, followed on,
    comes back to it — with the loop in words (`palette after acid.2
    after palette`): effect name → words. Refused at read and again at
    build: the effect takes the default placement."""
    by = {e.name: e for e in placed if _placed(e)}
    out: dict[str, str] = {}
    for e in by.values():
        path, cur = [e.name], e
        while cur.where is not None and cur.where[1] in by:
            nxt = cur.where[1]
            if nxt == e.name:
                out[e.name] = " ".join(f"{n} {by[n].where[0]}" for n in path) + f" {e.name}"
                break
            if nxt in path:
                break                         # a loop further on, not through this one
            path.append(nxt)
            cur = by[nxt]
    return out


@dataclass(frozen=True)
class HistoryAt:
    """The history node: what its capture holds (`HISTORY_OF`)."""

    holds: str = "scene"

    def __post_init__(self) -> None:
        if self.holds not in HISTORY_OF:
            raise ValueError(f"history holds {self.holds!r}: one of {', '.join(HISTORY_OF)}")


@dataclass(frozen=True)
class LookbackAt(_FrameAt):
    """A look-back: it records what is wired into its `image` into a ring
    of its own and makes the trail — picture in, trail out, laid over
    nothing (a composite lays it). `lookback` is declared by a wire naming it, as a frame kind;
    `lookback.<n>` by its entry, `{"kind": "lookback", "instance": n}`."""

    n: int = 1
    KIND: ClassVar[str] = "lookback"

    def __post_init__(self) -> None:
        if not isinstance(self.n, int) or isinstance(self.n, bool) or self.n < 1:
            raise ValueError(f"lookback instance {self.n!r}: a whole number from 1")

    @property
    def name(self) -> str:
        return "lookback" if self.n == 1 else f"lookback.{self.n}"

    def to_json(self) -> dict:
        d: dict[str, Any] = {"kind": "lookback"}
        if self.n != 1:
            d["instance"] = self.n
        return d


@dataclass(frozen=True)
class EchoAt:
    """A look-back frame as a source: `echo.<n>`, the ring's
    n-th newest commit (1 the newest, `OLD_ECHOES` the oldest). No input:
    it is read before this frame's capture writes, so no loop runs
    through it."""

    n: int

    def __post_init__(self) -> None:
        if (not isinstance(self.n, int) or isinstance(self.n, bool)
                or not 1 <= self.n <= OLD_ECHOES):
            raise ValueError(f"echo node: index {self.n!r}, a whole number from 1 to "
                             f"{OLD_ECHOES}")

    @property
    def name(self) -> str:
        return f"echo.{self.n}"

    def to_json(self) -> dict:
        return {"kind": "echo", "index": self.n}


def _echo_entry(e: dict) -> EchoAt:
    _entry_keys(e, "echo", ("index",))
    if "index" not in e:
        raise GraphError("echo node: names no index (echo.1 is the newest)")
    try:
        return EchoAt(e["index"])
    except ValueError as err:
        raise GraphError(str(err)) from err




# the dream node is retired — the dream is an effect file of that
# name (`shaders/fx/dream.glsl`). An old entry (`{"kind": "dream"}`) reads as
# that effect, the same name and port (`dream.image`), so a migration's read of
# an old section still reads it; the ladder's last step (`graphmigrate.dreams`)
# makes a saved dream its folded chain on load
def old_dream(e: dict) -> dict:
    """A `{"kind": "dream", "instance"?: n}` entry as the dream effect's."""
    _entry_keys(e, "dream", ("instance",))
    out: dict[str, Any] = {"kind": "effect", "file": "dream"}
    if "instance" in e:
        out["instance"] = e["instance"]
    return out


HOLDS_IS_A_WIRE = ("lookback holds: in a wired frame what the look-back records is a wire "
                   "— wire a picture into lookback.image")
INTO_IS_A_WIRE = ("{hands} into: in a wired frame the hands go into the scene by a wire — "
                  "wire {hands} into scene.geometry")
# `after` / `into` are the wires they stood for (`graphmigrate.placed_wires`
# writes them): a wired frame's entry that says one is not read, but by the
# migration (`read` with `placements`)
PLACEMENT_IS_A_WIRE = ("{name} {key} {where!r}: a placement is not read since /7 "
                       "— wire {name} on GRAPH")
COPY_IS_A_SLOT = ('copy node: gone — an effect draws on another picture by a slot '
                  'of its own: "slots": 2 on its entry, and wires into <effect>.slot.2.image '
                  'and out of <effect>.slot.2; a file older than this build is migrated on load')
OLD_ID_IN_A_WIRED_FRAME = "{old} is the old name: in a wired frame it is {new}"
# (a frame kind's entry outside a wired frame: the table has no such node)
FRAME_KIND_UNWIRED = ("{kind} node: only in a wired frame (the section says "
                      "\"frame\": \"wired\")")


def _hands_entry(e: dict, wired: bool = False) -> tuple[OldHandsAt, str | None]:
    if wired and "into" in e:
        # in a wired frame the hands go into the scene by a wire
        raise GraphError(INTO_IS_A_WIRE.format(hands=wired_hands_name(_instance(e))))
    _entry_keys(e, "hands", ("instance", "into", "draw", "laid"))
    laid = e.get("laid")
    if laid is not None and laid not in BLENDS:
        raise GraphError(f"hands node: laid {laid!r}, one of {', '.join(BLENDS)}")
    return OldHandsAt(_instance(e), draw=e.get("draw", "solid"),
                      into=e.get("into", "layer")), laid


def _effect_entry(e: dict) -> tuple[PlacedAt | None, str | None]:
    """(the instance, None), or — for a placement this build cannot honour
    (both keys at once, a name that is not a string or not in the
    placeable vocabulary) — (the instance at the default placement,
    or None for instance 1, which its wires name; the reason).
    `read_graph` notes the reason; the rest of the graph stands."""
    _entry_keys(e, "effect", ("instance", "file", "slots", *PLACE_KEYS))
    if "file" not in e:
        raise GraphError("effect node: names no file")
    file, n = e["file"], _instance(e)
    slots = e.get("slots", 1)                 # its slots (checked by PlacedAt)
    after, into = e.get("after"), e.get("into")
    if "after" not in e and "into" not in e:
        return PlacedAt(file, n, slots=slots), None
    PlacedAt(file, max(n, 2), slots=slots)    # the file's name is the file's, placed or not
    name = instance_name(file, n)
    if "after" in e and "into" in e:
        why = f"{name} after {after!r} and into {into!r} at once — one of the two"
    else:
        # a key present is a placement: an explicit null is not a name
        key, where = ("after", after) if "after" in e else ("into", into)
        why = placement_error(name, key, where)
        if why is None:
            return PlacedAt(file, n, slots=slots, after=after, into=into), None
    return PlacedAt(file, n, slots=slots).unplaced(), why


def _history_entry(e: dict, wired: bool = False) -> HistoryAt | LookbackAt:
    """A `history` entry, or the look-back's `{"kind": "lookback"}` of a
    wired frame, whose `holds` is a wire (`lookback.capture`). In a wired
    frame `history` is the old id (`OLD_ID_IN_A_WIRED_FRAME`;
    `graphmigrate.renamed` renames it)."""
    if e.get("kind") == "lookback":
        if "holds" in e:
            raise GraphError(HOLDS_IS_A_WIRE)
        _entry_keys(e, "lookback", ("instance",))
        return LookbackAt(_instance(e))
    if wired:
        raise GraphError(OLD_ID_IN_A_WIRED_FRAME.format(old="history", new=new_id("history")))
    _entry_keys(e, "history", ("holds",))
    return HistoryAt(e.get("holds", "scene"))


def _copy_entry(e: dict) -> None:
    """A copy is an effect's slot now — the entry is migrated on
    load (`graphmigrate.slots_of_copies`), never read here."""
    raise GraphError(COPY_IS_A_SLOT)


def echo_of(name: Any) -> tuple[str, int] | None:
    """A look-back's echo pin → (the look-back, k): `lookback.echo.3` →
    ("lookback", 3) — None for any other name."""
    m = _ECHO_PIN.fullmatch(name) if isinstance(name, str) else None
    return (m.group(1), int(m.group(2))) if m is not None else None


def capture_name(lookback: str) -> str:
    """A look-back's capture's render node (`lookback(capture)`,
    `lookback.2(capture)`): what records its `image` into its ring."""
    return f"{lookback}(capture)"


# the kinds an old section's entries may be: today's, the hands with
# `into`, an effect with a placement, the history, the look-back, the
# ring's echoes, and the `copy` entry (refused in words)
@dataclass(frozen=True)
class LayerAt(G._HandsPictureAt):
    """An old wired frame's hands layer (`hands.<n>.layer`): the hands
    drawn alone, to lay over a picture."""

    KIND: ClassVar[str] = OLD_LAYER


def _layer_entry(e: dict) -> LayerAt:
    _entry_keys(e, OLD_LAYER, ("instance",))
    return LayerAt(_instance(e))


NODE_KINDS: dict[str, Any] = {**G.NODE_KINDS, OLD_LAYER: _layer_entry,
                              "hands": _hands_entry, "effect": _effect_entry,
                              "history": _history_entry, LOOKBACK: _history_entry,
                              "echo": _echo_entry, "copy": _copy_entry}


# ---------------------------------------------------------------- the old wires


def d1_wires(effects) -> list[Wire]:
    """Placements (`PlacedAt.after` / `into`) as the wires they are
    short for: `after X` is `X → E.image`, `into Y` is `E → Y.image`
    (`output.<n>`, `after` or `into`: its image port)."""
    out = []
    for e in effects:
        if e is None or _where(e) is None:
            continue
        key, where = _where(e)
        if key == "after" and not where.startswith("output."):
            out.append(Wire(where, f"{e.name}.image"))
        else:
            out.append(Wire(e.name, f"{where}.image"))
    return out


@dataclass
class _WireCtx:
    """What a wire is checked against: the layer's name, the hands nodes,
    the effect instances this build has (None: any well-formed name), the
    composites declared, the placed effects (name → (key, where))."""

    layer: str = "hands"
    ghosts: frozenset[str] = frozenset({"ghost"})
    effects: set[str] | frozenset[str] | None = None
    composites: frozenset[str] = frozenset()
    placed: dict[str, tuple[str, str]] = field(default_factory=dict)
    # the switches declared, and every wire of the section (placements
    # too) — what `fx.image`'s source is followed through. None:
    # the wires are not known, the run is not checked (a drag on the canvas)
    switches: frozenset[str] = frozenset()
    wires: tuple[Wire, ...] | None = None
    # the delays, resizes and echoes declared (their names)
    delays: frozenset[str] = frozenset()
    resizes: frozenset[str] = frozenset()
    echoes: frozenset[str] = frozenset()
    # whether the section is a wired frame (its wires in the new ids,
    # `WIRED_TAKES`; `ghosts` then holds the hands nodes' new names, `hands`,
    # `hands.2` …). `slots`: the effects' slots past the first (their names,
    # `acid.slot.2`), None: any (a drag on the canvas)
    wired: bool = False
    slots: frozenset[str] | None = None
    # the look-backs declared (their names: `lookback` by a wire,
    # `lookback.<n>` by an entry), and whether the read is a migration's of
    # an old frame (`old_frame`: `lookback.capture` and `echo.<k>` are read, to
    # be rewritten — `graphmigrate.split_lookback`)
    lookbacks: frozenset[str] = frozenset({"lookback"})
    old_frame: bool = False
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
    # the scenes declared (`scene` by a wire, `scene.<n>` by an entry)
    scenes: frozenset[str] = frozenset({"scene"})

    def declared(self, kind: str) -> frozenset[str]:
        """The names of kind `kind` (one of `DECLARED`) the section declares
        (a frame kind's: none here — a wire of a wired frame declares it)."""
        return {"composite": self.composites, "switch": self.switches, "delay": self.delays,
                "resize": self.resizes, "echo": self.echoes,
                "lookback": self.lookbacks, "matte": self.mattes,
                "cut": self.cuts, "segment": self.segments,
                "cloud": self.clouds, "handmask": self.handmasks, "bodymask": self.bodymasks,
                "scene": self.scenes}.get(kind, frozenset())


FX_IMAGE_REFUSAL = ("fx.image takes the run from frame; to replace an output's picture "
                    "wire it into output.N.image")
# `frame` exists only as the run's head (it is the history's
# picture as the pipeline starts its effects), so a wire out of it goes into
# the run's first effect or `fx.image`, nowhere else
FRAME_SOURCE_REFUSAL = ("frame is the run's head: it goes into the run's first effect or "
                        "fx.image — the picture before the effects is history, after them "
                        "the run's last effect")


def _run_from_frame(src: str, wires) -> bool:
    """Whether `src` is `frame`, or an effect whose `image` chain of effects
    leads back to `frame` (what `fx.image` takes)."""
    seen: set[str] = set()
    while src != "frame":
        if wire_node_kind(src) != "effect" or src in seen:
            return False
        seen.add(src)
        into = [w.src for w in wires if w.dst == f"{src}.image"]
        if len(into) != 1:
            return False
        src = into[0]
    return True


def wire_error(w: Wire, ctx: _WireCtx | None = None) -> str | None:
    """Why wire `w` cannot be, in words — None when it can:
    a name that is no node, a port that does not exist, a port of another
    type, a geometry or mask wire (a hands node's place is its `into`),
    a layer or a hands node this graph lacks, an effect a placement
    already places. The canvas's drag says the same words. A wired
    frame's wire (`ctx.wired`) is checked by its own table (`_wired_error`)."""
    ctx = ctx if ctx is not None else _WireCtx()
    if ctx.wired:
        return _wired_error(w, ctx)
    src_kind = wire_node_kind(w.src)
    if src_kind is None:
        return f"no node {w.src!r}: a wire leaves {WIRE_FROM_WORDS}"
    if src_kind == "output":
        return f"{w.src} is an output: it makes nothing to wire on"
    if src_kind in NO_SOURCE:
        return f"{w.src} takes a picture and makes nothing to wire on"
    node, port = w.node, w.port
    kind = wire_node_kind(node)
    if kind is None or kind in ("ghost", "cover"):
        return f"no input {w.dst!r}: a wire goes into {WIRE_TO_WORDS}"
    takes = WIRE_TAKES[kind]
    if port not in takes:
        names = list(takes) if len(takes) < 4 else [next(iter(takes)), "…", [*takes][-1]]
        said = f"it takes {', '.join(names)}" if takes else "nothing is wired into it"
        return f"{node} has no port {port!r} ({said})"
    makes, want = WIRE_MAKES[src_kind], takes[port]
    if makes != want:
        return f"{w.src} makes {TYPE_WORDS[makes]}, {w.dst} takes {TYPE_WORDS[want]}"
    if want == GEOMETRY:
        return f"a hands node's place is its into ({w.src} into scene or layer), not a wire"
    if want == MASK:
        return "the cover is the history's own: no mask is wired"
    for name, k in ((w.src, src_kind), (node, kind)):
        if k == "effect" and ctx.effects is not None and name not in ctx.effects:
            return f"no {name} effect in this build"
        if k in DECLARED and k not in FRAME_KINDS and name not in ctx.declared(k):
            entry = (f'{{"kind": "echo", "index": {split_instance(name)[1]}}}' if k == "echo"
                     else f'{{"kind": "{k}"}}')
            return f"no {name} node in this graph (add one: {entry})"
    if kind == "fx" and ctx.wires is not None and not _run_from_frame(w.src, ctx.wires):
        return FX_IMAGE_REFUSAL
    # `frame` feeds the run only
    if w.src == "frame" and w.dst != "fx.image" and not (kind == "effect" and port == "image"):
        return FRAME_SOURCE_REFUSAL
    if src_kind == "layer" and w.src != ctx.layer:
        return f"no {w.src} layer in this graph ({ctx.layer} makes the layer)"
    if w.src == node:
        return f"{node} into itself makes a loop"
    if kind == "output" and port == "readout" and src_kind != "layer":
        return f"{w.dst} takes a hands layer's guide ({ctx.layer})"
    if kind == "composite" and port == "over" and src_kind == "history":
        return _LAID_OVER.format(name="history")
    if kind == "output" and port == "hands" and src_kind == "history":
        return _LAID_OVER_OUTPUT.format(name="history")
    # (an aux wire places nothing: a placed effect takes one where it sits)
    for name, k, into in ((node, kind, port != AUX), (w.src, src_kind, False)):
        if k == "effect" and name in ctx.placed and (into or kind != "effect"):
            key, where = ctx.placed[name]
            return f"{name} sits {key} {where!r} already (its node says so): one place"
    return None


# a wired frame's ports (the table of the global constraints): what each
# kind makes and takes. The shape and the hands make geometry, which goes
# into the scene alone (several wires, `MANY_PORTS`); the backdrop lays


CAPTURE_IS_IMAGE = ("{node}.capture is gone: a look-back records what is wired "
                    "into {node}.image, and a composite lays its trail")
ECHO_IS_A_PIN = ("{name} is the old name: a look-back's frames are its own "
                 "outputs — lookback.echo.{k}")
ECHO_RANGE = "{name}: a look-back holds {most} frames (echo.1 the newest … echo.{most})"
# the look-back paints into what reads it: the words for a wire
# laying it over, either frame's
_LAID_OVER = ("the {name} paints into what reads it, so it is not laid over: "
              "wire it under, or an effect after it over")
_LAID_OVER_OUTPUT = ("the {name} paints into what reads it, so it is not laid over: "
                     "wire it into the output's image, or an effect after it over")


def _wired_error(w: Wire, ctx: _WireCtx) -> str | None:
    """`wire_error` in a wired frame: `frame` and `fx` are gone,
    an old id is said by its new one, geometry goes into the scene alone,
    `ground` into an output's port alone, an output's guide takes a hands
    layer or guide; the rest — the types, the declared nodes, a loop into
    itself, the look-back laid over, one place — as in `wire_error`."""
    ends = (w.src, w.node)
    for name in ends:
        if name in ("frame", "fx"):
            return GONE_IN_A_WIRED_FRAME.format(name=name)
    for name in ends:
        if wire_node_kind(name, wired=True) is None and new_id(name) != name:
            return OLD_ID_IN_A_WIRED_FRAME.format(old=name, new=new_id(name))
    src_kind = wire_node_kind(w.src, wired=True)
    if src_kind is None:
        return f"no node {w.src!r}: a wire leaves {WIRED_FROM_WORDS}"
    if src_kind == "output":
        return f"{w.src} is an output: it makes nothing to wire on"
    if src_kind == "segment":
        return SEGMENT_IS_ITS_PINS.format(name=w.src)
    node, port = w.node, w.port
    kind = wire_node_kind(node, wired=True)
    if kind is None:
        return f"no input {w.dst!r}: a wire goes into {WIRED_TO_WORDS}"
    if kind == "output" and new_id(w.dst) != w.dst:
        return OLD_ID_IN_A_WIRED_FRAME.format(old=w.dst, new=new_id(w.dst))
    takes = takes_of(node, kind)                # an effect's (and a slot's) its file's
    for name, k in ((w.src, src_kind), (node, kind)):
        if k in ("lookback", "echo") and not ctx.old_frame:
            return f"{name}: {LOOKBACK_RETIRED}"     # (a migration reads it)
    if kind == "lookback" and port == "capture":
        # the look-back records its `image` — an old frame's
        # capture wire is read only by the migration that rewrites it
        if not ctx.old_frame:
            return CAPTURE_IS_IMAGE.format(node=node)
        takes = {**takes, "capture": IMAGE}
    for name, k in ((w.src, src_kind), (node, kind)):
        if k == "echo" and echo_of(name) is None and not ctx.old_frame:
            return ECHO_IS_A_PIN.format(name=name, k=split_instance(name)[1])
        if k == "echo" and echo_of(name) is not None and echo_of(name)[1] > OLD_ECHOES:
            return ECHO_RANGE.format(name=name, most=OLD_ECHOES)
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
            if ctx.effects is not None and effect not in ctx.effects:
                return f"no {effect} effect in this build"
            if ctx.slots is not None and name not in ctx.slots:
                have = max(1, sum(1 for x in ctx.slots if effect_of(x) == effect))
                return SLOT_NOT_DECLARED.format(name=name, effect=effect, have=have,
                                                s="" if have == 1 else "s", k=n)
        if k == "effect" and ctx.effects is not None and name not in ctx.effects:
            return f"no {name} effect in this build"
        if k in ("hands", "layer", "guide"):
            hands = name if k == "hands" else hands_of(name)
            if hands not in ctx.ghosts:
                n = split_instance(hands)[1]
                return (f"no {hands} node in this graph (add one: "
                        f'{{"kind": "hands", "instance": {n}}})')
        if k == "echo" and echo_of(name) is not None:
            # an echo pin is its look-back's: that one declared
            name, k = echo_of(name)[0], "lookback"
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
            entry = (f'{{"kind": "echo", "index": {split_instance(name)[1]}}}' if k == "echo"
                     else f'{{"kind": "{k}"}}')
            return f"no {name} node in this graph (add one: {entry})"
    if w.src == node:
        return f"{node} into itself makes a loop"
    if kind == "output" and port == "guide" and src_kind not in ("layer", "guide", GROUND):
        return f"{w.dst} takes a hands layer or a hands guide (hands.layer, hands.guide …)"
    # (the trail is a picture with alpha, laid on by a composite like any
    # other)
    for name, k, into in ((node, kind, port != AUX), (w.src, src_kind, False)):
        if k == "effect" and name in ctx.placed and (into or kind != "effect"):
            key, where = ctx.placed[name]
            return f"{name} sits {key} {where!r} already (its node says so): one place"
    return None


def _later(w: Wire, wired: bool, old_frame: bool = False) -> bool:
    """Whether wire `w` is read only after this frame (no dependency, never
    on a loop): one into a delay (its picture is last frame's), or into
    `lookback.capture`, which the ring records for the frames after, once
    every end has run, or into a look-back's `image`, what it records so
    (its trail is the frames before this one);
    but in an old frame (`old_frame`, the migration's) `lookback.image` was
    the picture the trail was laid on, read this frame."""
    kind = wire_node_kind(w.node, wired=wired)
    return (kind == "delay"
            or (wired and (w.dst == "lookback.capture"
                           or (not old_frame and kind == "lookback" and w.port == "image"))))


def _old_frame(wires) -> bool:
    """Whether wired `wires` are an old frame's: its look-back
    records `lookback.capture`."""
    return any(w is not None and w.dst == "lookback.capture" for w in wires)


def wire_loops(wires: list[Wire], wired: bool = False) -> dict[Wire, str]:
    """The wires on a loop — a node reading, through wires, its own
    picture — each with the loop in words (`acid.2 → palette → acid.2`).
    A wire makes its node depend on its source — but a wire into a delay:
    a delay's picture is last frame's, so it depends on nothing this
    frame, and such a wire is never on a loop. `wired`: a wired frame's
    wires (`_later`: the capture's too). Over drawn wires only — a pin (`scene.cover`) is its node, so a
    loop through it runs through the scene."""
    deps: dict[str, set[str]] = {}
    old_frame = wired and _old_frame(wires)
    for w in wires:
        _depend(deps, w, wired, old_frame)
    out: dict[Wire, str] = {}
    for w in wires:
        if _later(w, wired, old_frame):
            continue
        path = _loop_path(deps, w)
        if path is not None:
            out[w] = " → ".join(path)
    return out


def _depend(deps: dict[str, set[str]], w: Wire, wired: bool, old_frame: bool = False) -> None:
    """Wire `w`'s dependency (`wire_loops`) into `deps`: its node reads its
    source, a pin its node — none for a wire read after the frame."""
    if not _later(w, wired, old_frame):
        deps.setdefault(w.node, set()).add(w.src)
        if wired and pin_node(w.src) is not None:
            deps.setdefault(w.src, set()).add(pin_node(w.src))


def loop_closers(stand: list[Wire], wires: list[Wire | None]) -> dict[int, str]:
    """Which of a wired frame's `wires`, read in order over the
    wires that `stand` (and the earlier ones of `wires` kept), close a loop
    — index into `wires` → why, in `loop_words`. A wire that closes one is
    not read on: those after it are read without it. None in `wires` (an
    entry that is no wire) is passed over. The one-way migration's question
    of an old section's own wires against the frame written for it
    (`graphmigrate.wired_section`)."""
    deps: dict[str, set[str]] = {}
    old_frame = _old_frame([*stand, *wires])        # (an old frame's, before the split)
    for w in stand:
        _depend(deps, w, True, old_frame)
    out: dict[int, str] = {}
    for k, w in enumerate(wires):
        if w is None or _later(w, True, old_frame):
            continue
        path = _loop_path(deps, w)
        if path is not None:
            out[k] = loop_words(" → ".join(path), _hops(path))
            continue
        _depend(deps, w, True, old_frame)
    return out


def loop_words(path: str, hops: set[tuple[str, str]]) -> str:
    """The refusal for a wired frame's loop `path` (`shape → scene →
    shape`) whose (reader, read) edges are `hops`: through the
    faces when it runs through a wire into `scene.geometry` (the scene's
    one port), else plain (`LOOP_PLAIN`)."""
    if any(_kind(r) == "scene" for r, _ in hops):
        return LOOP_FACES.format(path=path)
    return LOOP_PLAIN.format(path=path)


def _read_wires(raw: Any, ctx: _WireCtx, d1: list[Wire]) -> tuple[tuple[Wire, ...], list[str]]:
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
    ctx.wires = (*d1, *wires)          # what `fx.image`'s run is followed through
    for w in wires:
        why = wire_error(w, ctx)
        if why is not None:
            notes.append(f"wire {w} — {why}")
        else:
            ok.append(w)
    # two wires into one port (placements count): each refused, the port
    # keeps its default (or its placement). But in a wired frame the scene's
    # geometry takes several, drawn in section order, and there an `into` is
    # a fold of what the port reads (the migration's `placed_wires`), not a
    # second wire into it — so an output's own picture (a through's slots)
    # and the look-back's take their wire with an effect placed into them
    into: dict[str, list[Wire]] = {}
    folds = {w for w in d1 if (w.src in ctx.placed and ctx.placed[w.src][0] == "into")
             or w.dst.startswith("output.")} if ctx.wired else set()
    for w in (*(w for w in d1 if w not in folds), *ok):
        into.setdefault(w.dst, []).append(w)
    for dst, ws in into.items():
        if len(ws) > 1 and not (ctx.wired and is_many_port(dst)):
            srcs = " and ".join(x.src for x in ws)
            for w in ws:
                if w in ok:
                    ok.remove(w)
                    notes.append(f"wire {w} — {dst} takes one wire, and {len(ws)} go into "
                                 f"it ({srcs}): it keeps its default")
    # an effect no wire feeds sits into one port (its `into`); to feed
    # more, wire its input (a wired frame's names in its kinds)
    def kind(name: str) -> str | None:
        return wire_node_kind(name, wired=ctx.wired)

    fed = {w.node for w in (*d1, *ok) if kind(w.node) == "effect" and w.port != AUX}
    outs: dict[str, list[Wire]] = {}
    for w in ok:
        if kind(w.src) == "effect" and kind(w.node) != "effect":
            outs.setdefault(w.src, []).append(w)
    # (not in a wired frame — there no wire is short for an `into`, and an effect with no input reads nothing: unreached,
    # drawn faint, its outs kept)
    for e, ws in outs.items():
        if e not in fed and len(ws) > 1 and not ctx.wired:
            for w in ws[1:]:
                ok.remove(w)
                notes.append(f"wire {w} — {e} has no wire in, so it sits into one port "
                             f"({ws[0].dst}): wire its input to feed more")
    loops = wire_loops([*d1, *ok], wired=ctx.wired)
    for w in list(ok):
        if w in loops:
            ok.remove(w)
            # a wired frame's wires say the faces themselves, so its loops
            # are worded by `loop_words`
            why = (loop_words(loops[w], _hops(loops[w].split(" → ")))
                   if ctx.wired else f"that makes a loop ({loops[w]})")
            notes.append(f"wire {w} — {why}")
    return tuple(w for w in wires if w in ok), notes


def split_wires(wires, placed=()) -> tuple[tuple[PlacedAt, ...], tuple[Wire, ...]]:
    """The wire list as the default graph builds it: (the effects the
    wires place as a placement entry would — an effect fed by one wire and wired into
    nothing sits `after` its source; one wired into one output's or the
    history's `image` port and fed by none sits `into` it — and the wires
    left, each built as an edge: into an output's port, the history's
    image, a composite's, or an effect both fed and wired on). `placed`:
    the section's own placements (an effect they place is not placed again).
    Only for a section with no run: one with a `frame` run is read with no
    shortening (`GraphSpec.wiring`)."""
    own = {e.name for e in placed}
    # an aux wire is always an edge (`is_aux`), never a placement
    aux = tuple(w for w in wires if is_aux(w))
    wires = [w for w in wires if not is_aux(w)]
    is_fx = {w.node: True for w in wires if wire_node_kind(w.node) == "effect"}
    ins: dict[str, Wire] = {w.node: w for w in wires if is_fx.get(w.node)}
    outs: dict[str, list[Wire]] = {}
    for w in wires:
        if wire_node_kind(w.src) == "effect" and not is_fx.get(w.node):
            outs.setdefault(w.src, []).append(w)
    synth: list[PlacedAt] = []
    edges: set[Wire] = set()
    for name in sorted(set(ins) | set(outs)):
        i, o = ins.get(name), outs.get(name, [])
        if name in own:                      # (refused at read)
            continue
        file, n = split_instance(name)
        # a wire is shortened only from a place a placement has a word for; from a channel, `frame`, a switch … it is a branch, an edge
        if (i is not None and not o and wire_node_kind(i.src) != "composite"
                and placement_error(name, "after", i.src) is None):
            synth.append(PlacedAt(file, n, after=i.src))
        elif (i is None and len(o) == 1 and o[0].port == "image"
              and (o[0].node == "history" or o[0].node.startswith("output."))):
            synth.append(PlacedAt(file, n, into=o[0].node))
        else:
            edges.update([*([i] if i is not None else []), *o])
    for w in wires:
        if wire_node_kind(w.src) != "effect" and not is_fx.get(w.node):
            edges.add(w)
    return tuple(synth), tuple(w for w in wires if w in edges) + aux


# ---------------------------------------------------------------- the old section


@dataclass(frozen=True)
class OldSpec(GraphSpec):
    """An old section, read (`read`): a `graph.GraphSpec` that may be
    unwired (`wired` False), whose effects may be placed (`PlacedAt.after`
    / `into`), and with the old history's word (`history`)."""

    wired: bool = False
    history: HistoryAt = HistoryAt()
    # how the layer of hands node `laid_on` was laid on at an output (an old
    # hands entry's `laid`): over, add, depth, screen
    laid: str = "over"
    laid_on: int = 1

    def wiring(self) -> OldWiring:
        """The wiring this section says. The wires a
        placement would write short are placements (`split_wires`), after
        the section's own; the rest are the wiring's `wires`. Only in a
        section with no run — one with a run (a wire from `frame` or into
        `fx.image`) shortens nothing, so its placements are its own entries
        and every other wire is an edge."""
        # (hands 1 was every old frame's, with no entry; none given in the
        # old words is hands 1 too, `OldWiring.nodes`)
        hands = tuple(sorted(self.hands if any(h.n == 1 for h in self.hands)
                             or not (self.hands or self.wired)
                             else (OldHandsAt(), *self.hands), key=lambda h: h.n))
        placed = tuple(e for e in self.effects if _placed(e))
        if self.wired:
            # a wired frame's wires are every wire, as they stand (no run, no
            # shortening, no backdrop channel)
            return OldWiring(hands=hands, blend=self.laid, placed=placed, wires=self.wires,
                          composites=self.composites(), wired=True, slots=self.slots,
                          laid_on=self.laid_on, keys=self.keys, clouds=self.clouds)
        run, wires = None, self.wires
        if any(w.src == "frame" or w.dst == "fx.image" for w in wires):
            # the section says the run (every loadable patch loaded on this
            # build does, `graphmigrate`): its wires are the run, not edges.
            # The faces', the pattern's and the backdrop's wires are edges
            # like any other, and so are a switch's
            run = run_of(self)
            wires = tuple(w for w in wires if w not in _run_wires(run))
        # a channel straight into the backdrop is the backdrop, node for node (`MediaNode(alpha_of="backdrop_alpha")`)
        back = next((w for w in wires if w.dst == "backdrop.image"
                     and wire_node_kind(w.src) == "media"), None)
        if back is not None:
            wires = tuple(w for w in wires if w != back)
        if run is None:
            synth, edges = split_wires(wires, placed)
        else:
            # a section with a run shortens no wire to a placement: a wire is
            # a wire. An effect with nothing out of it is an unreached
            # branch, never run (GRAPH and the FX page read the wires, so a
            # shortened wire would draw what they say reaches nothing); the
            # section's own placements still place.
            # A section with no run keeps the shortening, and its migration
            # writes each as the placement entry it stood for
            # (`graphmigrate.migrate`), so an old loadable patch draws as it did
            synth, edges = (), wires
            edges = _reached_edges(edges, run, placed)
        return OldWiring(hands=hands, blend=self.laid, history=self.history.holds,
                      placed=placed + synth, wires=edges, composites=self.composites(),
                      backdrop=back.src.partition(".")[2] if back is not None else "",
                      run=run)

    @property
    def echoes(self) -> tuple[EchoAt, ...]:
        """The look-back frames the section reads, by index."""
        return self._of("echo")

    @property
    def frame_nodes(self) -> tuple:
        """The frame kinds' entries, the look-back's among them, as read, in
        section order."""
        return tuple(got for k, got in self.others if k in FRAME_KINDS)

    @property
    def lookbacks(self) -> tuple[LookbackAt, ...]:
        """The look-backs the section declares by an entry
        (`lookback` may be, `lookback.<n>` must be), by instance."""
        return self._of("lookback")

    def all_wires(self) -> list[Wire]:
        """Every wire this graph says: the placements as the
        wires they are short for (`d1_wires`), then the wire list."""
        return [*d1_wires(self.effects), *self.wires]

    def effect_names(self) -> frozenset[str]:
        """Every effect instance the section names — by an
        entry, a wire's end, a slot's effect — the ones that exist
        while it is landed (`FxState.hold`): instance 1 of a file too, only
        when named."""
        out = {e.name for e in self.effects}
        out |= {effect_of(name) for w in self.all_wires() for name in (w.src, w.node)
                if wire_node_kind(name, wired=self.wired) == "slot"}
        out |= {name for w in self.all_wires() for name in (w.src, w.node)
                if wire_node_kind(name, wired=self.wired) == "effect"}
        return frozenset(out)

    def to_json(self) -> dict:
        """The section as a loadable patch writes it: every node that is not the
        default, in a fixed order (hands by instance, effects by file and
        instance, the history, then later kinds' entries as read).

        A wired frame writes every hands entry — hands 1,
        which is always there, and each one declared — and `laid` on the
        one whose layer it is, `over` too: nothing of it is left for a
        default to say."""
        nodes: list[dict] = []
        layer = self.laid_on if self.wired else self.wiring().layer_node().n
        hands = {h.n: h for h in self.hands}
        if layer not in hands and (self.laid != "over" or self.wired):
            hands[layer] = OldHandsAt(layer)
        if self.wired:
            hands.setdefault(1, OldHandsAt(1))
        for n in sorted(hands):
            h = hands[n]
            d: dict[str, Any] = {"kind": "hands"}
            if h.n != 1:
                d["instance"] = h.n
            if _into(h) != "layer":
                d["into"] = _into(h)
            if h.draw != "solid":
                d["draw"] = h.draw
            if h.n == layer and (self.laid != "over" or self.wired):
                d["laid"] = self.laid
            if len(d) > 1 or self.wired:
                nodes.append(d)
        for e in sorted(self.effects, key=lambda e: (e.file, e.n)):
            d = {"kind": "effect", "file": e.file}
            if e.n != 1:                       # instance 1: no instance key (placed, or kept unwired)
                d["instance"] = e.n
            if _where(e) is not None:
                d[_where(e)[0]] = _where(e)[1]
            if e.slots != 1:                   # its slots, only when more than one
                d["slots"] = e.slots
            nodes.append(d)
        if self.history.holds != "scene":
            nodes.append({"kind": "history", "holds": self.history.holds})
        for kind, got in self.others:
            to = getattr(got, "to_json", None)
            nodes.append(to() if to is not None else {"kind": kind, **dict(got)})
        # a wired frame says so first
        head = {FRAME_KEY: WIRED_FRAME} if self.wired else {}
        # the keyed nodes last, and only when there are any (a section with
        # none writes no key)
        tail = {KEYS_KEY: list(self.keys)} if self.keys else {}
        if not self.wires:                     # a graph with no wires is all placements, short
            return {**head, "nodes": nodes, **tail}
        return {**head, "nodes": nodes, "wires": [w.to_json() for w in self.wires], **tail}


def read(section: Any, effects: set[str] | frozenset[str] | None = None, *,
         placements: bool = False) -> OldSpec:
    """An old loadable patch's `graph` section → its `OldSpec`; raises `GraphError`
    (the reason in words) for anything not even the old words say — a kind
    not in `NODE_KINDS`, a key a node does not take, a value out of its
    choices, two nodes of one instance, two hands layers, `laid` on a
    hands node that makes no layer. The caller notes it; the section is
    not read (black), nothing filled in.

    A placement this build cannot honour is not a reason to
    drop the graph — both keys at once, a name that is not a string or
    not in the placeable vocabulary (`placement_error`; `effects`: the
    effect files on disk, so `after: "teapot"` is refused — None takes
    any well-formed effect name), or a loop of placed effects
    (`placement_loops`) — the effect takes the default placement
    (where its wires put it, none for an instance on no wire) and the
    reason rides in `GraphSpec.notes`.

    A wired frame reads no placement — an entry's `after` / `into` is
    dropped with a note (`PLACEMENT_IS_A_WIRE`), the effect where its wires
    put it — but with `placements`, for an old frame the migration is about
    to rewrite as wires (`graphmigrate.placed_wires`)."""
    if not isinstance(section, dict):
        raise GraphError(f"not an object but {type(section).__name__}")
    extra = sorted(set(section) - {"nodes", "wires", FRAME_KEY, KEYS_KEY})
    if extra:
        raise GraphError(f"no key {', '.join(map(repr, extra))} (it takes nodes, wires, "
                         "frame and keys)")
    # the marker — a wired frame, its one value
    if FRAME_KEY in section and section[FRAME_KEY] != WIRED_FRAME:
        raise GraphError(FRAME_VALUE.format(value=section[FRAME_KEY]))
    wired = FRAME_KEY in section
    entries = section.get("nodes", [])
    if not isinstance(entries, list):
        raise GraphError("nodes is not a list")
    hands: dict[int, HandsAt] = {}
    laid: dict[int, str] = {}
    found: dict[tuple[str, int], PlacedAt | None] = {}
    history: HistoryAt | None = None
    others: list[tuple[str, Any]] = []
    notes: list[str] = []
    for e in entries:
        if not isinstance(e, dict) or not isinstance(e.get("kind"), str):
            raise GraphError(f"a node that names no kind: {e!r}"[:120])
        if e["kind"] == "dream":
            e = old_dream(e)               # the dream effect's entry
        kind = e["kind"]
        reader = NODE_KINDS.get(kind)
        if reader is None:
            raise GraphError(f"unknown node kind {kind!r} (this build knows "
                             f"{', '.join(sorted(NODE_KINDS))})")
        if not wired and kind in FRAME_KINDS:
            raise GraphError(FRAME_KIND_UNWIRED.format(kind=kind))
        try:
            # a wired frame's hands take no `into`, and `history` is its old id
            got = reader(e, wired=wired) if kind in ("hands", "history") else reader(e)
        except GraphError:
            raise
        except (ValueError, TypeError) as err:
            raise GraphError(str(err)) from err
        if kind == "hands":
            h, how = got
            if h.n in hands:
                raise GraphError(f"two hands nodes of instance {h.n}")
            hands[h.n] = h
            if how is not None:
                laid[h.n] = how
        elif kind == "effect":
            at, why = got
            key = (e["file"], _instance(e))
            if key in found:
                raise GraphError(f"two effect nodes {key[0]} instance {key[1]}")
            place = next((k for k in PLACE_KEYS if k in e), None)
            if wired and not placements and place is not None:
                # a wired frame says where an effect sits by wires
                # (a placement is not read, honoured or not)
                why = PLACEMENT_IS_A_WIRE.format(name=instance_name(*key), key=place,
                                                 where=e[place])
                at = PlacedAt(*key, slots=e.get("slots", 1))
            found[key] = at
            if why is not None:
                notes.append(why)
        elif kind == "history":
            if history is not None:
                raise GraphError("two history nodes")
            history = got
        elif kind == "lookback" and wired and not placements:
            # a live frame holds no look-back — a saved one is public parts
            # by the ladder's last step (`graphmigrate.lookbacks`)
            notes.append(f"{got.name}: {LOOKBACK_RETIRED}")
        else:
            if kind in DECLARED and any(
                    k == kind and o.n == got.n for k, o in others):
                raise GraphError(f"two {kind} nodes of instance {got.n}")
            others.append((kind, got))
    # a placement on an effect this build does not have (an instance
    # the section does not hold, a file not on disk) …
    known = None
    if effects is not None:
        known = {instance_name(split_instance(f)[0], 1) for f in effects} | {
            instance_name(f, k) for (f, n) in found for k in range(2, n + 1)}
    for key, at in list(found.items()):
        if at is None or at.where is None or _PLACE_NODE.fullmatch(at.where[1]):
            continue
        why = placement_error(at.name, *at.where, effects=known)
        if why is not None:
            notes.append(why)
            found[key] = at.unplaced()
    # … and a loop of placed effects: each at the default placement
    loops = placement_loops([at for at in found.values() if at is not None])
    for key, at in list(found.items()):
        if at is not None and at.name in loops:
            notes.append(f"{at.name} {at.where[0]} {at.where[1]!r} — that makes a loop "
                         f"({loops[at.name]})")
            found[key] = at.unplaced()
    effects_at = tuple(found[k] for k in sorted(found) if found[k] is not None)
    raw_wires = section.get("wires")
    if wired:
        # hands 1 is always there, and its entry is written (`to_json`):
        # read with or without it, the spec is one spec
        hands.setdefault(1, OldHandsAt(1))
    keys = _read_keys(section.get(KEYS_KEY, []), wired, notes)
    spec = OldSpec(hands=tuple(hands[n] for n in sorted(hands)),
                     history=history if history is not None else HistoryAt(),
                     effects=effects_at, others=tuple(others), notes=tuple(notes), wired=wired,
                     keys=keys)
    try:
        wiring = spec.wiring()
    except ValueError as err:
        raise GraphError(str(err)) from err
    layer = wiring.layer_node().n
    if wired and laid:
        # in a wired frame any hands node may have a layer, so `laid` sits on the entry whose layer is laid — one of them
        if len(laid) > 1:
            raise GraphError(" and ".join(f"hands {n}" for n in sorted(laid))
                             + ": laid twice (one hands entry says how the layer is laid on)")
        layer = next(iter(laid))
    for n, how in laid.items():
        if n != layer:
            said = wired_hands_name(layer) if wired else hands_name(layer)
            raise GraphError(f"hands {n}: laid {how!r}, but {said} makes the layer")
    spec = replace(spec, laid=laid.get(layer, "over"), laid_on=layer if wired else 1)
    if "wires" not in section:
        return spec
    # the wire list — each wire this build cannot honour (no
    # such node or port, a port of another type, two into one port, a
    # loop) is a note and that port's default; the rest stand
    names = {e.name for e in effects_at}
    named = wired_hands_name if wired else hands_name
    ctx = _WireCtx(layer=layer_name(layer),
                   ghosts=frozenset(named(h.n) for h in wiring.nodes()),
                   effects=None if known is None else known | names,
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
                   echoes=frozenset(e.name for e in spec.echoes),
                   placed={e.name: e.where for e in effects_at if e.placed},
                   wired=wired, slots=frozenset(x.name for x in spec.slots),
                   lookbacks=frozenset({"lookback", *(lb.name for lb in spec.lookbacks)}),
                   scenes=frozenset({"scene", *(x.name for x in spec.scenes)}),
                   old_frame=placements)
    wires, wire_notes = _read_wires(raw_wires, ctx, d1_wires(effects_at))
    if ctx.effects is not None and wire_notes:
        wires, wire_notes = _through_missing(raw_wires, ctx, d1_wires(effects_at),
                                             wires, wire_notes, spec, {split_instance(f)[0] for f in effects})
    spec = replace(spec, wires=wires, notes=spec.notes + tuple(wire_notes))
    try:
        spec.wiring()
    except ValueError as err:
        raise GraphError(str(err)) from err
    return spec


def _read_keys(raw: Any, wired: bool, notes: list[str]) -> tuple[str, ...]:
    """The section's `"keys"`: the node names keyed, sorted, each
    once. A list of anything else is refused (`GraphError`); a name that is
    no node of a wired frame is a note and dropped (the rest stands). An
    unwired (old) section keys nothing."""
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        raise GraphError(f"{KEYS_KEY} is not a list of node names")
    out = set()
    for name in raw:
        if not wired or wire_node_kind(name, wired=True) is None:
            notes.append(KEY_NOT_A_NODE.format(name=name))
        else:
            out.add(name)
    return tuple(sorted(out))


def _through_missing(raw: Any, ctx: _WireCtx, d1: list[Wire], wires: tuple[Wire, ...],
                     notes: list[str], spec: GraphSpec, files: set[str]
                     ) -> tuple[tuple[Wire, ...], list[str]]:
    """`_read_wires`' result with a run's wires through an effect file this
    machine lacks kept: `frame → foo → acid → fx.image` with
    no `foo` on disk is read as if `foo` were there — the run, and the
    faces' run, keep every wire — so the section a save writes still holds
    them for the Mac that has the file, and the renderer reads the run
    through it (the build: `foo` dormant, said, the run closed over
    it). Only the run's wires on an effect whose *file* is missing are
    kept; a wire on any other missing effect stays refused."""
    every, _ = _read_wires(raw, replace(ctx, effects=None), d1)
    probe = replace(spec, wires=every)
    # (a wired frame's run is the one into All outputs, from whatever heads it)
    if ctx.wired:
        found = list(run_back(probe, f"{ALL_OUTPUTS}.image"))
    else:
        found = list(run_of(probe, "frame", "fx.image"))
    found += run_of(probe, "pattern", "shape.faces")
    missing = {e for e in found if split_instance(e)[0] not in files}
    if not missing:
        return wires, notes
    back = {w for w in every if w not in wires and (w.src in missing or w.node in missing)}
    if not back:
        return wires, notes
    stood = set(wires)
    keep = tuple(w for w in (Wire.of(e) for e in raw) if w in stood or w in back)
    return keep, [n for n in notes if not any(n.startswith(f"wire {w} — ") for w in back)]


def _is_sink(w: Wire) -> bool:
    """Whether wire `w` goes into a sink port of a wired frame (`SINK_PORTS`:
    a whole kind's ports, or one port by its full name)."""
    return any(w.dst == p if "." in p else wire_node_kind(w.node, wired=True) == p
               for p in SINK_PORTS)


def reaches(spec: GraphSpec) -> frozenset[str]:
    """`graph.reaches` of an old section: a wired one's walk is seeded by
    the old look-back's capture too (`SINK_PORTS`). An unwired one's: every
    node with a path, through wires into picture ports, to a sink (`SINKS`:
    an output, the pipeline end, the faces, the pattern's media, the
    backdrop, the history), its placements read as the wires they are
    short for."""
    if spec.wired:
        return _wired_reaches(spec)
    wires = [w for w in spec.all_wires() if w.port in _PICTURE_PORTS]
    into: dict[str, list[str]] = {}
    for w in wires:
        into.setdefault(w.node, []).append(w.src)
    todo = [src for node, srcs in into.items() if wire_node_kind(node) in SINKS
            for src in srcs]
    got: set[str] = set()
    while todo:
        name = todo.pop()
        if name in got:
            continue
        got.add(name)
        todo.extend(into.get(name, ()))
    return frozenset(got)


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


def _run_wires(run: tuple[str, ...]) -> set[Wire]:
    """The wires of the run `frame → run… → fx.image` (`frame → fx.image`
    for the empty one)."""
    names = ["frame", *run]
    out = {Wire(a, f"{b}.image") for a, b in zip(names, run)}
    out.add(Wire(names[-1], "fx.image"))
    return out


# the sinks a wire's picture is drawn at: an output, the history, and
# the faces, the pattern's layer and the backdrop
_DRAWN_AT = ("output", "history", "shape", "pattern", "backdrop")


def _reached_edges(edges: tuple[Wire, ...], run: tuple[str, ...],
                   placed: tuple[PlacedAt, ...]) -> tuple[Wire, ...]:
    """`edges` without the wires into an effect, a composite or a switch
    that reaches nothing this graph draws (an unreached node has no node and
    never runs). What is drawn: an output's or the history's port, the
    faces, the pattern's layer, the backdrop, an effect of the run,
    and a placed effect where it sits (its own wires and those the
    placement would write short) — and whatever feeds one of those through
    a picture port. A resize or a delay is kept by the same rule (`reaches`':
    a delay's input is followed only once the delay is reached), so a wire
    into an unreached one is dropped and it is never built."""
    wires = [*d1_wires(placed), *edges]
    into: dict[str, list[str]] = {}
    for w in wires:
        if w.port in _PICTURE_PORTS:
            into.setdefault(w.node, []).append(w.src)
    todo = [*run, *(e.name for e in placed),
            *(w.src for w in wires if wire_node_kind(w.node) in _DRAWN_AT)]
    got: set[str] = set()
    while todo:
        name = todo.pop()
        if name in got:
            continue
        got.add(name)
        todo.extend(into.get(name, ()))
    return tuple(w for w in edges
                 if wire_node_kind(w.node) not in ("effect", "composite", "switch", "resize",
                                                   "delay")
                 or w.node in got)

