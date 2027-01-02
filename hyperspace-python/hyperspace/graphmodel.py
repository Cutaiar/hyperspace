"""GRAPH's model as values: the nodes, ports and cables the edit layer
(`graphview`) builds, and the pure words on pins and ids the page and the
edit layer both read.

The engine's view (`graphview.build`) holds in `VNode.ref` and `VCable.ref`
the live object each stands for (the `Binding`, the `Modifier`, the device,
the render node, a macro's `Sub`). The view a client reads
(`graphview.values`, `Surface.graph`) is the same structure with each
`ref` a value of this module instead: `NodeRef` (a node's words: the
names of its object's classes, `is_a`, its name, effect, kind, role, said
words …), `RowRef` (a route or a desk row: its source, target, op, switch
and whether the meta controller keeps it, `key`), `SubRef` (a macro's
subscriber), `ModRef` (a modifier an input cable feeds) and `WireRef` (a
wire of the loadable patch's graph); each node carries what its side pane
says of it (`NodeWords`), each cable its words. A value names the same thing its live
object did, by the attribute names the live object gives them, so a word
function reads either.

A pure leaf: the standard library and `nodespec`'s node words, another pure
leaf (`tools/panel_reach.py`'s `PURE`)."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import MISSING, dataclass, field, fields
from typing import Any

from .nodespec import (
    FED_BY_NOTHING,
    GROUND,
    NODE_MODE_RGB,  # noqa: F401 — read as graphmodel.NODE_MODE_RGB
    SWITCH_PORTS,
    WIRE_ITS_INPUT,
)

# signal kinds a port and a cable carry: values and triggers, then the
# render graph's (`graph.IMAGE` … `graph.CAMERA`, the same words)
VALUE, TRIGGER = "value", "trigger"
IMAGE, MASK, GEOMETRY = "image", "mask", "geometry"
FIELD, STACK, CAMERA = "field", "stack", "camera"
TYPES = (VALUE, TRIGGER, IMAGE, GEOMETRY, MASK, FIELD)
# the render types: a saved stack inlet too
RENDER_TYPES = (IMAGE, GEOMETRY, MASK, FIELD, STACK, CAMERA)

KINDS = ("device", "source", "lfo", "env", "seq", "modifier", "macro", "group",
         "render", "output", "channel", "metagroup")
# the meta controller's group of a patch's meta members: a node of the meta section,
# ``metagroup:<patch>``, drawn whatever patch is loaded (`graphview.build`)
META_GROUP = "metagroup"
# the kinds a wired frame's node is drawn as (its render-side ones)
FRAME_VKINDS = ("render", "output", "channel")
# ``lane`` is a sequencer lane's envelope binding (``seq.<l>.env``,
# a fixed link the sequencer fires directly — no row), drawn as a cable
# ``listen`` is what a param's listening tag matched (`routing.Bindings.heard`:
# a derived row, `ref`), drawn dashed
LISTEN = "listen"
SINK = "sink"       # a value going out to a device (a sink row)
CABLE_KINDS = ("route", "setter", "sub", "input", "render", "lane", LISTEN, SINK)
NODE_MODE = "node_mode"    # a controller's control on a node's param (`nodemode`)
IN, OUT = "in", "out"
BASE, MOD, DEPTH = "base", "mod", "depth"
# which layout map a node's position is saved in
PATCH_SECTION, META_SECTION = "preset", "meta"
# the modulator banks the canvas draws a node per voice of
# (``lfo.<n>``, ``env.<n>``: the scheme is the node's kind and the params'
# group), in drawing order, and the sequencer's one node
BANK_SCHEMES = ("lfo", "env")
SEQ = "seq"
STUB_IN, STUB_OUT = "nin", "nout"         # a node's single in / out stub
GROUP_IN, GROUP_OUT = "gin", "gout"      # a group node's boundary pins
OUT_PINS = ("out", "bus", "rout")
MASK_PIC = "mask"                         # a mask node's thumbnail (`graphview.THUMBS`)
PICTURE = "picture"                       # a picture node's thumbnail (`graphview.THUMBS`)
PICTURE_ON_VALUE = "{node} goes onto a picture cable, not a route"   # a picture node let go on a route


# The canvas's units
# The canvas's text, boxes, pins and spacing are all a quarter bigger than
# the panel's — one factor, so the
# layout's units still hold what the page draws in them; each unit whole
# (the editor puts a node on a whole pixel: a half one reads as a drag)
SCALE = 1.25
COL_W = float(round(260 * SCALE))  # canvas units between two columns
ROW_H = float(round(22 * SCALE))   # one port line
HEAD_H = float(round(34 * SCALE))  # a node's title and padding
# the air under a node's title band, between it and the first row it
# carries. Its own term, not part of HEAD_H: the title line itself has not
# moved, and HEAD_H is where a collapsed node's stubs sit (`PIN_DY`) and
# how much room a steep cable is given (`LANE_MAX`)
BAND_AIR = float(round(7 * SCALE))
GAP = float(round(28 * SCALE))     # between two nodes of a column
GROUP_BAR = HEAD_H                 # an open group's title bar, over its region
SUMMARY_LINES = 5          # at most, under a collapsed node's title


# ---------------------------------------------------------------- what a node or cable stands for

def class_names(ref: Any) -> tuple[str, ...]:
    """The class names `ref` stands for, its own first: a `NodeRef`'s
    `types`, a live object's classes; none for None."""
    if isinstance(ref, NodeRef):
        return ref.types
    return () if ref is None else tuple(k.__name__ for k in type(ref).__mro__ if k is not object)


def is_a(ref: Any, cls: str) -> bool:
    """Does `ref` stand for an object of class `cls` (a class's name, its own
    or a base's)?"""
    return cls in class_names(ref)


@dataclass(frozen=True)
class SubRef:
    """A macro's subscriber: `base` names a param, or `depth` names a route
    by (source, target); `lo` and `hi` are its range."""

    base: str | None = None
    depth: tuple[str, str] | None = None
    lo: float = 0.0
    hi: float = 1.0


@dataclass(frozen=True)
class NodeRef:
    """What a node stands for, in words: `types` its object's class names,
    its own first (`is_a`); a render node's `name` and an effect's `effect`
    instance; a device's or a modifier's `kind`, a device's `role`, `status`
    and list `entry`, a modifier's `id` and `inputs`; the render node's own
    `said` words (a point cloud's, its view node's: `VNode.said`) and a
    mask's `refused` ones; a macro's `subs`; an
    interface's `channels`; and `primary`, a gamepad whose adapter is the
    pad the panel draws."""

    types: tuple[str, ...] = ()
    name: str = ""
    effect: str = ""
    kind: str = ""
    role: str = ""
    id: str = ""
    status: str = ""
    said: str = ""
    refused: str = ""
    inputs: tuple[str, ...] = ()
    subs: tuple[SubRef, ...] = ()
    channels: tuple[str, ...] = ()
    entry: Mapping[str, Any] = field(default_factory=dict)
    primary: bool = False

    def channel_names(self) -> tuple[str, ...]:
        return self.channels


@dataclass(frozen=True)
class RowRef:
    """A row of the binding table a cable stands for (a route, a desk / pad /
    key row): its fields as the row has them, and whether the meta
    controller keeps it (`meta`, `routing.is_meta_row`)."""

    source: str
    target: str
    op: str = "fire"
    value: float = 1.0
    enabled: bool = True
    scale: str | None = None
    when: str | None = None
    layer: str = ""
    meta: bool = False

    @property
    def key(self) -> tuple[str, str, str, bool]:
        return row_key(self)


def row_key(row: Any) -> tuple[str, str, str, bool]:
    """A row as the routing read names it: (source, target, op, enabled)
    (`ui_routing._route_of`) — a `RowRef`'s or a live row's."""
    return (row.source, row.target, row.op, bool(row.enabled))


@dataclass(frozen=True)
class ModRef:
    """A modifier an input cable feeds: its `id`, `kind`, `inputs` and lane `address`."""

    id: str
    kind: str = ""
    inputs: tuple[str, ...] = ()
    address: str = ""


@dataclass(frozen=True)
class WireRef:
    """A wire of the loadable patch's graph: `src`, a node's name, into
    `dst`, ``<node>.<port>``; `depth`, how deep a field into a knob goes."""

    src: str
    dst: str
    depth: float = 1.0

    @property
    def node(self) -> str:
        return self.dst.rpartition(".")[0]

    @property
    def port(self) -> str:
        return self.dst.rpartition(".")[2]


# ---------------------------------------------------------------- the model

@dataclass
class VPort:
    """One port. `pins` are its connection points: one for a source, a
    modifier input or a render port; a param port's `base` and `mod`
    stubs (and `depth` while a route lands on it). `param` is the param
    id for a param port; `addr` the source address a source port reads;
    `live` the reading (a source's 0–1 lane, a param's effective norm),
    None while it is not live."""

    id: str
    name: str
    direction: str
    type: str = VALUE
    group: str = ""
    patched: bool = False
    live: float | None = None
    pins: tuple[str, ...] = ()
    param: str | None = None
    addr: str | None = None
    bipolar: bool = False        # a source centred on its rest (a hand's roll, a stick)
    # the device layer a desk port sends on ("" every layer: an
    # invariant control, any other device's port) and whether that layer is
    # up this frame (`refresh`: the table's latch, `Bindings.layer_of`)
    layer: str = ""
    up: bool = True

    def __post_init__(self):
        if not self.pins:
            self.pins = (self.id,)


@dataclass(frozen=True)
class NodeWords:
    """What the side pane says of a node that only the edit layer can work
    out, as values (`graphview.node_words`): a render node's canvas kind
    (`canvas`, `graphview.kind_of`) and a frame node's header (`head`,
    `graphview.side_head`); the pads its pane draws (`pads`: each its param
    ids, label and flip, `params.NODE_PADS`); a switch's param (`switch`); a
    channel's letter (`letter`); a switch's input pins, in1 … in8
    (`inputs`); and a point cloud's device role
    (`device`, "" none), the roles its pick offers ("" last, `devices`) and
    which of them the registry has (`listed`). And a picture node's words
    for a drag: what it takes when nothing feeds it (`needs`: "a field", "a
    picture"; `graphview.needs_input`), why it never goes onto a cable
    (`never`, "" when it may; `graphview.drop_refusal`), the inlets a drop
    asks between (`asks`, a composite's under and over; `inlet_choices`)
    and whether it takes a cable over, making a picture from none
    (`source`, `is_source`)."""

    canvas: str = ""
    head: str = ""
    pads: tuple[tuple[tuple[str, ...], str, str], ...] = ()
    switch: str = ""
    inputs: tuple[str, ...] = ()
    letter: str = ""
    device: str = ""
    devices: tuple[str, ...] = ()
    listed: tuple[str, ...] = ()
    needs: str = ""
    never: str = ""
    asks: tuple[str, ...] = ()
    source: bool = False


@dataclass
class VNode:
    """One node: `id` (its layout key), `kind` (KINDS), `label`, `ports`
    in drawing order, `grey` (a device that is not connected, a source no
    device publishes), `status` (the device's, said on hover), `ref` what
    it stands for: in the engine's view the live object (the device, the
    render node, the `Modifier`), in a client's its `NodeRef`."""

    id: str
    kind: str
    label: str
    ports: list[VPort] = field(default_factory=list)
    grey: bool = False
    status: str = ""
    ref: Any = None
    # a layered device's node is one layer's (`layer`, of the
    # device of `role`), lit while that layer is up (`up`, `refresh`); a
    # `placeholder` is a role the registry has no device for (grey, its
    # cables waiting)
    layer: str = ""
    role: str = ""
    up: bool = True
    placeholder: bool = False
    # how many cables start or end on this node (`build`), for
    # its collapsed lines
    wires: int = 0
    # whether it sits with nothing in and nothing out (`build`: not drawn
    # until it is wired or picked)
    idle: bool = False
    # an effect switched off (`effect_off`): in the section and drawn, its
    # title quiet — the picture passes it by
    off: bool = False
    # an effect, composite or switch the loadable patch's graph holds
    # that no path leads from to a sink (`graph.reaches`): kept, never run,
    # drawn faint with the line "reaches nothing" — never idle
    faint: bool = False
    # faint because nothing is wired into its input, though it may reach
    # an output — said as what it needs, not "reaches nothing"
    unfed: bool = False
    # how this node's thumbnail is found (`THUMBS`' word:
    # "picture", "scene", "window", "mask"), None for a node that stays
    # text (the modulation side, a group, the camera)
    thumb: str | None = None
    # an interface's node: how many analyzers listen to it (`attach_clusters`);
    # while it is folded its ports are their lanes' outlets
    children: int = 0
    # a client's view: what its side pane says of it (`NodeWords`); None in the engine's
    words: NodeWords | None = None
    # on a client's copy (`graphview.values`): which layout map holds its
    # position (`PATCH_SECTION`, `META_SECTION`: `graphview.home`) and whether
    # it is outside the loadable patch (`graphview.outside`); "" and False
    # on the engine's own view
    home: str = ""
    outside: bool = False
    # the render node its picture and its GPU time are kept under (a client's
    # read: `graph.picture_of`, an effect's its slot 1's); None: its own name
    picture: str | None = None
    # what the build says of the node's object in words (a point cloud's
    # device, `graph.cloud_said`), the first of its lines; "" none
    said: str = ""

    def port(self, pid: str) -> VPort | None:
        return next((p for p in self.ports if p.id == pid), None)


@dataclass
class VCable:
    """One cable from an output pin to an input pin. `ref` is what it
    stands for: in the engine's view the `Binding`, (macro id, `Sub`),
    (`Modifier`, input index), the `graph.Wire` of a render cable, (the
    desk's role, the row) for node mode, (lane, envelope id) for a lane; in
    a client's the same with `RowRef`, `SubRef`, `ModRef` and `WireRef`
    for the live parts. `off` a cable
    that cannot act whatever its source reads (a disabled row, a target no
    registry holds or no performer may drive, a cable `Router.modgraph` keeps
    off to break a loop, a depth subscriber on a route that is not there);
    `dormant` that, or a source not live this frame. `depth` the route's
    effective depth (`value × scale × Π depth subs`); `label` what the
    hover says beside the reading."""

    id: str
    src_port: str
    dst_port: str
    type: str = VALUE
    live: float | None = None
    dormant: bool = False
    ref: Any = None
    kind: str = "route"
    off: bool = False
    depth: float | None = None
    label: str = ""
    addr: str | None = None
    # the subgraph node the cable is inside of: the page draws it only while
    # that node is open (ui_graph.is_open); "" for every other cable
    inside: str = ""
    # a client's view: the cable as a bundle's hover lists it, "<source port> →
    # <param>" (`graphview.cable_words`); "" in the engine's
    words: str = ""
    # a client's view: the depths its menu offers a field wire into a knob,
    # each with its words (`graphview.depth_choices`); none for any other
    depths: tuple[tuple[float, str], ...] = ()


@dataclass(frozen=True)
class LayoutMap:
    """One of the engine's two layout maps as a client reads it: the loaded
    patch's or the meta controller's (`library.layout_map`). `token` names the map's
    owner for as long as it lives, `serial` the load that gave it its places
    (a load moves it, an undo of the load puts it back), and `places` its
    positions, node id → [x, y] in layout units."""

    token: int
    serial: int
    places: Mapping[str, Any]


@dataclass
class View:
    """Both graphs' nodes and cables. The engine's (`graphview.build`) keeps
    the loadable patch's graph spec (`graph.GraphSpec`) as `spec`; a
    client's (`graphview.values`) has none, and carries instead the spec's
    `wires` (`WireRef`), the nodes the preset-only view draws (`shown`,
    `graphview.patch_only`), whether a patch is loaded (`loaded`), the
    graph `epoch` its ids are good for (`Surface.epoch_of`) and `landing`:
    which deck it is of (1 or 2) and the name its loaded patch landed as
    (None for none); `pin_pictures`, each output pin whose picture is a render
    node of its own (`graphview.pin_picture`: a segment's `fg` and `bg`), by
    the pin, its node's name; `layouts`, the loaded patch's layout map and the
    meta controller's (`LayoutMap`, None where there is none)."""

    nodes: list[VNode] = field(default_factory=list)
    cables: list[VCable] = field(default_factory=list)
    spec: Any = None
    pins: dict[str, tuple[str, str]] = field(default_factory=dict)   # pin → (node, port)
    # the loadable patch's groups on the canvas (`attach_groups`)
    groups: list = field(default_factory=list)
    # the interfaces with analyzers listening (`attach_clusters`)
    clusters: list = field(default_factory=list)
    wires: tuple[WireRef, ...] = ()
    shown: frozenset[str] | None = None
    loaded: bool = False
    epoch: int = 0
    landing: tuple[int, str | None] = (0, None)
    pin_pictures: dict[str, str] = field(default_factory=dict)
    layouts: tuple[LayoutMap | None, LayoutMap | None] = (None, None)

    def group(self, gid: str):
        """Group `gid` (a `VGroup`), or None."""
        return next((g for g in self.groups if g.id == gid), None)

    def cluster(self, nid: str):
        """The cluster whose interface node is `nid` (a `VCluster`), or None."""
        return next((c for c in self.clusters if c.id == nid), None)

    def node(self, nid: str) -> VNode | None:
        # by an index kept while the node list is the same list of the same
        # length (`refresh` asks it per cable every frame)
        idx = self.__dict__.get("_index")
        if idx is None or idx[0] is not self.nodes or idx[1] != len(self.nodes):
            idx = self.__dict__["_index"] = (self.nodes, len(self.nodes),
                                             {n.id: n for n in reversed(self.nodes)})
        n = idx[2].get(nid)
        if n is not None and n.id == nid:
            return n
        return next((n for n in self.nodes if n.id == nid), None)

    def owner(self, pin: str) -> tuple[VNode, VPort | None] | None:
        """The node and port a pin belongs to."""
        hit = self.pins.get(pin)
        if hit is None:
            return None
        n = self.node(hit[0])
        if n is None:
            return None
        # each node's ports by id, kept while its port list is the same list
        # of the same length (a built view's lists are only added to or replaced)
        kept = self.__dict__.setdefault("_ports", {})
        at = kept.get(id(n))
        if at is None or at[0] is not n.ports or at[1] != len(n.ports):
            at = kept[id(n)] = (n.ports, len(n.ports), {q.id: q for q in reversed(n.ports)})
        return n, at[2].get(hit[1])

    def made_of(self) -> tuple:
        """What the memos below were worked out from: these very lists, at
        this length. A built view's lists are only ever added to or replaced."""
        return (id(self.nodes), len(self.nodes), id(self.cables), len(self.cables),
                len(self.pins), id(self.spec), sum(len(n.ports) for n in self.nodes),
                tuple((id(g), len(g.members)) for g in self.groups),
                tuple((id(c), c.open) for c in self.clusters))

    def source_owners(self) -> list[tuple[VNode, VPort | None] | None]:
        """`owner` of each cable's source pin, in the cables' order: the
        view's structure, so worked out once a view (`refresh` reads it every
        frame, and a port's search is a walk of its node's ports)."""
        return self.memo("owners", lambda: [self.owner(c.src_port) for c in self.cables])

    def memo(self, what: str, make: Callable[[], Any]) -> Any:
        """`make()`, kept while the view is made of the same things (`made_of`)."""
        kept = self.__dict__.setdefault("_memo", {})
        at = self.made_of()
        got = kept.get(what)
        if got is None or got[0] != at:
            got = kept[what] = (at, make())
        return got[1]

    def cables_of(self, nid: str) -> list[VCable]:
        """Every cable into or out of node `nid`."""
        pins = {p for n in self.nodes if n.id == nid for port in n.ports for p in port.pins}
        return [c for c in self.cables if c.src_port in pins or c.dst_port in pins]

    def to_json(self) -> dict[str, Any]:
        """A client's view as JSON (`view_json`); the engine's own (with a `spec`) has none."""
        return view_json(self)

    @classmethod
    def from_json(cls, doc: Any) -> View:
        """The view `to_json` wrote, read back equal to it, its shared parts shared (`from_view_json`)."""
        return from_view_json(doc)[0]


@dataclass
class VBundle:
    """Several value and trigger cables from node `src` to node `dst`
    drawn as one wire: all of them while both nodes are collapsed; while
    one is expanded, those on one of its ports (`out_pin` or `in_pin`).
    `type` is TRIGGER when every cable is a trigger, else VALUE; `live`
    the largest |reading| of its live cables (None while none is live);
    `dormant` while every cable is."""

    id: str
    src: str
    dst: str
    type: str = VALUE
    cables: list[VCable] = field(default_factory=list)
    live: float | None = None
    dormant: bool = False
    # an end that is not a stub: an expanded node's port, or a folded
    # group's boundary pin (a param's row, a lane's out); "" for a stub
    out_pin: str = ""
    in_pin: str = ""

    @property
    def count(self) -> int:
        return len(self.cables)

    @property
    def src_port(self) -> str:
        return self.out_pin or stub_out(self.src)

    @property
    def dst_port(self) -> str:
        return self.in_pin or stub_in(self.dst)


def node_of(view: View, pin: str) -> str:
    """The id of the node pin `pin` is on (a stub's own node), "" if none."""
    return stub_node(pin) or view.pins.get(pin, ("",))[0]


def wiring(view: View, collapsed: Callable[[str], bool],
           drawn: Callable[[VCable], bool] | None = None,
           shown: Callable[[str], bool] | None = None,
           folded: Mapping[str, Any] | None = None
           ) -> tuple[list[tuple[VCable, str, str]], list[VBundle]]:
    """What the canvas draws this frame for `view`: the cables drawn one
    wire each, as (cable, the pin it leaves, the pin it lands on), and the
    bundles. A value or trigger cable between two `collapsed` nodes goes
    into the bundle of its (source node, target node) pair. One with a
    single collapsed end keeps its expanded end's port and is drawn to the
    collapsed node's stub: one wire of its own, or, where several cables
    join that port to that node, their bundle (`VBundle.out_pin`,
    `in_pin`). A render cable stays itself, its collapsed ends moved to
    the node's stub; a cable between two expanded nodes is drawn as it is.
    `drawn(cable)` (a desk template's
    closed rows: False) leaves a cable out altogether, and so does
    `shown(node id)` False for either end (an idle node is not
    drawn). Bundles are in the order of their first cable;
    their readings are this frame's.

    `folded` (`folded(view)`: a folded group's member id
    → its `VGroup`) — a cable with both ends inside one folded group is not
    drawn (the one place a cable is folded away); a cable with
    one end inside is re-ended at the group node, at the boundary pin its
    `ends` say (else the group's stub), as an expanded end: a render cable
    one wire to its typed pin, a value cable bundled per (node, pin) when
    its other end is collapsed, so each row keeps its own wire; a group's
    bundle stays a bundle when it holds one cable."""
    rows: list[tuple[VCable, str, str, tuple[str, str, str, str, bool] | None]] = []
    pairs: dict[tuple[str, str, str, str, bool], VBundle] = {}
    ported: set[tuple[str, str, str, str, bool]] = set()    # an end is a node's own port
    for c in view.cables:
        if drawn is not None and not drawn(c):
            continue
        s, d = node_of(view, c.src_port), node_of(view, c.dst_port)
        gs = folded.get(s) if folded else None
        gd = folded.get(d) if folded else None
        if gs is not None and gs is gd:
            continue                        # inside a folded group
        a, z = "", ""                       # a folded group's pins, when an end is one
        if gs is not None:
            s, a = gs.id, gs.ends.get(c.id, (None, None))[0] or stub_out(gs.id)
        if gd is not None:
            d, z = gd.id, gd.ends.get(c.id, (None, None))[1] or stub_in(gd.id)
        if shown is not None and not (shown(s) and shown(d)):
            continue
        shut_s = not a and collapsed(s)
        shut_d = not z and collapsed(d)
        src = a or (stub_out(s) if shut_s else c.src_port)
        dst = z or (stub_in(d) if shut_d else c.dst_port)
        if c.kind == "render" or c.type in RENDER_TYPES:
            rows.append((c, src, dst, None))
        elif shut_s or shut_d:
            # node mode's rows have a bundle of their own, or a mixed one on a
            # collapsed node reads white (`ui_graph._bundle_colour`)
            own = c.kind == NODE_MODE
            p, q = ("" if shut_s else src), ("" if shut_d else dst)
            k = (s, d, p, q, own)
            b = pairs.get(k)
            if b is None:
                bid = f"bundle:{p or s}>{q or d}" + ("|node" if own else "")
                b = pairs[k] = VBundle(bid, s, d, out_pin=p, in_pin=q)
            if (p or q) and not (a or z):
                ported.add(k)
            b.cables.append(c)
            rows.append((c, src, dst, k))
        else:
            rows.append((c, src, dst, None))
    # the only cable between a node's own port and a collapsed node is itself
    alone = {k for k in ported if pairs[k].count == 1}
    singles = [(c, src, dst) for c, src, dst, k in rows if k is None or k in alone]
    for k in alone:
        del pairs[k]
    for b in pairs.values():
        b.type = TRIGGER if all(c.type == TRIGGER for c in b.cables) else VALUE
    bundles = list(pairs.values())
    readings(bundles)
    return singles, bundles


def readings(bundles: Iterable[VBundle]) -> None:
    """Each bundle's reading this frame from its cables' (`refresh` moved
    them): the largest live |reading|, dormant while every cable is — so a
    page may keep `wiring`'s answer while the collapse state holds."""
    for b in bundles:
        lives = [abs(c.live) for c in b.cables if c.live is not None and not c.dormant]
        b.live = max(lives) if lives else None
        b.dormant = all(c.dormant for c in b.cables)


def stub_in(nid: str) -> str:
    """Node `nid`'s single input stub (its bundles and collapsed render cables)."""
    return f"{STUB_IN}:{nid}"


def stub_out(nid: str) -> str:
    """Node `nid`'s single output stub."""
    return f"{STUB_OUT}:{nid}"


def is_stub(pin: str) -> bool:
    return pin_kind(pin) in (STUB_IN, STUB_OUT)


def stub_node(pin: str) -> str:
    """The node a stub pin belongs to ("" for any other pin)."""
    return pin.partition(":")[2] if is_stub(pin) else ""


def stub_pin(view: View, pin: str) -> str:
    """What a stub stands for in a drag: a node's ``out`` stub, when the
    node has exactly one output pin (a modifier's lane, an LFO's, a macro's
    bus), is that pin — so a collapsed modifier is patched from its stub
    with no picker on its side; any other pin is itself."""
    if pin_kind(pin) != STUB_OUT:
        return pin
    n = view.node(stub_node(pin))
    outs = [q for port in (n.ports if n is not None else ()) if port.direction == OUT
            for q in port.pins]
    return outs[0] if len(outs) == 1 else pin


def meta_group_id(patch: str) -> str:
    """The canvas id of the meta controller's group of patch `patch`."""
    return f"{META_GROUP}:{patch}"


def meta_group_patch(gid: Any) -> str | None:
    """The patch a meta controller's group's id names; None for any other id."""
    if not isinstance(gid, str):
        return None
    head, colon, slug = gid.partition(":")
    return slug if head == META_GROUP and colon and slug else None


def group_pin(gid: str, direction: str, key: str) -> str:
    """A group node's boundary pin: ``gin:group.1/<key>`` (into the group:
    a member's port, a param row, a modifier input), ``gout:group.1/<key>``
    (out of it: a member's picture, a member's lane)."""
    return f"{GROUP_IN if direction == IN else GROUP_OUT}:{gid}/{key}"


def is_group_pin(pin: str) -> bool:
    return pin_kind(pin) in (GROUP_IN, GROUP_OUT)


@dataclass
class VGroup:
    """One group of the loaded patch on the canvas: its `id`
    (``group.<n>``), `name`, provenance `patch` (the slug it was spawned
    from, or None), its entry's canvas ids (`nodes`) and the view's nodes of
    the ones a group may hold and the view has (`members`), whether it is
    `open`. Its boundary: `ports` — the group node's pins, in drawing order
    (each picture cable into a member, typed; each out of one; each member
    lane going out; each member param a control row or a crossing route lands
    on, and each member modifier's input read from outside) — `ends`, each
    crossing cable's id → the group pins it is re-ended at while folded
    (source, target; None where that end is outside), `inside` the cables
    with both ends inside (not drawn while folded), `real` each pin → the
    member pin it stands for (a drag onto it lands there), `rows` each pin
    → the cables at it, `thumb` the member whose picture is its last
    picture outlet (the thumbnail on the folded node), and
    `kept_by_host` (the rows a spawn's conflict sheet gave the
    loadable patch — drawn when present)."""

    id: str
    name: str
    nodes: list[str] = field(default_factory=list)
    members: list[VNode] = field(default_factory=list)
    open: bool = False
    patch: str | None = None
    ports: list[VPort] = field(default_factory=list)
    ends: dict[str, tuple[str | None, str | None]] = field(default_factory=dict)
    inside: frozenset[str] = frozenset()
    real: dict[str, str] = field(default_factory=dict)
    rows: dict[str, list[VCable]] = field(default_factory=dict)
    thumb: str | None = None
    thumb_pin: str | None = None        # `thumb`'s outlet, a segment's own pin (`pin_picture`)
    kept_by_host: list = field(default_factory=list)

    @property
    def ids(self) -> frozenset[str]:
        """The member node ids."""
        return frozenset(n.id for n in self.members)

    def port(self, pin: str) -> VPort | None:
        return next((p for p in self.ports if p.id == pin), None)

    def rect(self, positions: Mapping[str, Any], size: Callable[[str], tuple[float, float]]
             ) -> tuple[float, float, float, float] | None:
        """The members' bounding rect (x0, y0, x1, y1) from their
        `positions` (node id → (x, y)) and `size(node id)` → (w, h); None
        with no member placed. A group has no position of its own (the
        layout keeps its members')."""
        boxes = []
        for n in self.members:
            xy = positions.get(n.id)
            if xy is None:
                continue
            w, h = size(n.id)
            boxes.append((float(xy[0]), float(xy[1]), float(xy[0]) + w, float(xy[1]) + h))
        if not boxes:
            return None
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))


def region(rect: tuple[float, float, float, float] | None, margin: float = GAP
           ) -> tuple[float, float, float, float] | None:
    """An open group's region round its members' `rect`: `margin` (`GAP`)
    on every side."""
    if rect is None:
        return None
    x0, y0, x1, y1 = rect
    return (x0 - margin, y0 - margin, x1 + margin, y1 + margin)


def leaves(area: tuple[float, float, float, float] | None,
           box: tuple[float, float, float, float]) -> bool:
    """Does node rect `box` lie wholly outside region `area` (a member
    dragged so — **ungroup one**)? Touching or overlapping it is
    still inside: the region grows to hold it."""
    if area is None:
        return False
    return box[2] < area[0] or box[0] > area[2] or box[3] < area[1] or box[1] > area[3]


def group_picture(view: View, g: VGroup) -> VNode | None:
    """The node a folded group's thumbnail is of: its last picture outlet's
    (`thumb`), or for a segment's `fg` or `bg` that pin's own picture, as a
    node of its own name (`thumb_name` finds it by the id)."""
    n = view.node(g.thumb) if g.thumb else None
    if n is None or g.thumb_pin is None:
        return n
    return VNode(f"render:{g.thumb_pin}", n.kind, n.label, thumb=PICTURE)


def folded(view: View) -> dict[str, VGroup]:
    """Each member node id of a folded group → its group (`wiring`'s
    `folded`; the page leaves those nodes off the canvas)."""
    return {n.id: g for g in view.groups if not g.open for n in g.members}


@dataclass
class VCluster:
    """An interface (an `audio-in` device) and the analyzers listening to
    it (`AnalyzerDevice.source` is the interface's role), drawn as one node:
    `id` (the interface's node id, ``device:<role>``), `head` that node,
    `members` the analyzers' nodes in list order, whether it is `open`
    (the analyzers drawn, each one node with a port per band lane) or folded
    (the default: the analyzers left off the canvas, the cables from their
    lanes leaving the head's `ports`, one outlet per lane a cable leaves).
    A folded cluster's `ends` (each such cable's id → the outlet pin it is
    re-ended at, as `VGroup.ends`), `real` (each outlet pin → the lane pin
    behind it, what a drag from it starts from) and `rows` (each outlet →
    its cables). Presentation only: the analyzers stay entries of the device
    list, and no cable or row changes."""

    id: str
    head: VNode
    members: list[VNode] = field(default_factory=list)
    open: bool = False
    ports: list[VPort] = field(default_factory=list)
    ends: dict[str, tuple[str | None, str | None]] = field(default_factory=dict)
    real: dict[str, str] = field(default_factory=dict)
    rows: dict[str, list[VCable]] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.head.label

    @property
    def ids(self) -> frozenset[str]:
        """The analyzers' node ids."""
        return frozenset(n.id for n in self.members)

    def port(self, pin: str) -> VPort | None:
        return next((p for p in self.ports if p.id == pin), None)


def folded_clusters(view: View) -> dict[str, VCluster]:
    """Each analyzer node id of a folded cluster → its cluster (the page
    leaves those nodes off the canvas, and `wiring` re-ends their cables at
    the interface's node)."""
    return {n.id: c for c in view.clusters if not c.open for n in c.members}


def group_of(view: View, nid: str) -> VGroup | None:
    """The group node `nid` is a member of, or None."""
    return next((g for g in view.groups if nid in g.ids), None)


def view_group_of_pin(view: View, pin: str) -> VGroup | VCluster | None:
    """The group a boundary pin (``gin:group.1/…``) is on, or the cluster
    whose outlet it is (``gout:device:scarlett/…``), or None."""
    if not is_group_pin(pin):
        return None
    gid = pin.partition(":")[2].partition("/")[0]
    return view.group(gid) or view.cluster(gid)


def real_pin(view: View, pin: str) -> str:
    """What a folded group's boundary pin stands for in a drag: the member pin behind it (a member's picture port, a param's
    ``mod`` stub, a modifier's input, a member's lane), or for a folded
    cluster's outlet the analyzer's lane; any other pin is itself."""
    if not is_group_pin(pin):
        return pin
    g = view_group_of_pin(view, pin)
    return g.real.get(pin, pin) if g is not None else pin


def pin_kind(pin: str) -> str:
    """A pin's prefix: ``out`` / ``bus`` / ``rout`` (outputs), ``mod`` /
    ``base`` / ``depth`` / ``in`` / ``rin`` (inputs)."""
    return pin.partition(":")[0]


def is_output(pin: str) -> bool:
    return pin_kind(pin) in OUT_PINS


def sections(n: VNode) -> list[str]:
    """The port groups expanded node `n` draws a header line for, in port
    order: every named group, when its ports are in more than one group.
    Ports in no group (an output, a picture port) have no header."""
    groups = list(dict.fromkeys(p.group for p in n.ports))
    return [g for g in groups if g] if len(groups) > 1 else []


def by_section(n: VNode) -> list[VPort]:
    """Node `n`'s ports with each group's together, the groups in the order
    their first ports come and each group's ports in their own order — so a
    section is drawn once, however its ports are scattered among the rest."""
    order = {g: i for i, g in enumerate(dict.fromkeys(p.group for p in n.ports))}
    return sorted(n.ports, key=lambda p: order[p.group])


def visible(n: VNode, unfolded=frozenset()) -> list[VPort]:
    """The ports expanded node `n` draws. A section (`sections`) starts
    folded: its header says how many ports it holds, and under it are only
    its patched ports — so no cable ever ends on a pin that is not drawn —
    until it is unfolded (`(node id, group)` in `unfolded`). A port in no
    section is always drawn."""
    folds = set(sections(n))
    return [p for p in by_section(n)
            if p.patched or p.group not in folds or (n.id, p.group) in unfolded]


def kept(c: VCable, b: VNode) -> bool:
    """Is cable `c` (into node `b`) what is kept for the frames after — a
    loop by design, drawn back where its delay sits?"""
    return is_a(b.ref, "Delay") and c.dst_port.endswith("/image")


def voice_of(nid: str) -> tuple[str, int] | None:
    """``lfo.3`` → ("lfo", 3), ``env.7`` → ("env", 7); None for any other id."""
    scheme, dot, n = nid.partition(".")
    if scheme in BANK_SCHEMES and dot and n.isdecimal() and int(n) >= 1:
        return scheme, int(n)
    return None


def mask_words(n: VNode) -> str:
    """Why mask node `n` makes no mask, in its own words: "subject is not in
    this build", a worker's error, off, nothing wired. Empty when it has no
    refusal: a mask nothing asked for is plainly black."""
    return getattr(n.ref, "refused", "") if n.thumb == MASK_PIC else ""


def channel_names(n: VNode) -> list[str]:
    """Interface node `n`'s channels (``<role>:<n>``), [] while it has none."""
    try:
        return list(n.ref.channel_names())
    except Exception:  # noqa: BLE001 — a line never takes the page down
        return []


def scene_links(wires: Iterable[Any], name: str) -> tuple[list[str], list[str], list[str]]:
    """Scene `name`'s neighbours among the loadable patch's `wires`, as node
    names: what is wired into its geometry, the camera wired into its
    camera, and the nodes its picture goes into (a node once, however many
    ports)."""
    wires = tuple(wires)
    drawn = [w.src for w in wires if w.node == name and w.port == "geometry"]
    seen = [w.src for w in wires if w.node == name and w.port == "camera"]
    onward: list[str] = []
    for w in wires:
        if w.src == name and w.node not in onward:
            onward.append(w.node)
    return drawn, seen, onward


# ---------------------------------------------------------------- GRAPH's words
#
# What the page and the edit layer both say: the words on a node, a cable,
# a menu and a refusal, and the lines a collapsed node shows (`summary`).

# a bank's voice in words (one, many): the picker's entries, the refusals
BANK_WORDS = {"lfo": ("LFO", "LFOs"), "env": ("envelope", "envelopes")}


REACHES_NOTHING = "reaches nothing"     # the spec's canvas word for an unreached node


# a faint node fed by nothing and wired onward (`graph.hungry`) — the
# words the builder's dormant line and the FX pane say
FED_BY_NOTHING_LINE = f"{FED_BY_NOTHING} — {WIRE_ITS_INPUT}"


# the picker's starters ▸ — each a pre-wired group, one
# undo step, every node and cable ordinary after it. (key, the item's words)
STARTERS = (("scene", "scene chain"), ("tracers", "tracers"),
            ("tracers+dream", "tracers + dream"), ("dream", "dream on a picture"),
            # a delay loop with a blend on a picture
            # ("feedback", not "echo": `echo.k` is the look-back's frame)
            ("feedback", "feedback"),
            # the tracked hands laid over a picture, their guide last
            ("hands", "hands over"),
            # channel a segmented, its foreground over the scene
            ("cut-out", "cut-out"))


# the starters a picture cable's menu offers, that cable their picture
CABLE_STARTERS = ("tracers", "tracers+dream", "dream", "feedback", "hands")


FEEDBACK_FEEDS_NOTHING = "feeds nothing: wire its picture somewhere first"


# a node's thumbnail by how it is found (`graphview.THUMBS`): a geometry's
# (a hands node's too) is the scene that draws it, an output's its window
SCENE_PIC, WINDOW_PIC = "scene", "window"


# an effect's thumbnail switched to the test card (the node's "card" chip,
# `ui_graph.card_shown`): not the picture it made but the test card put
# through it (`render.card_through`). The page asks with this word; no kind
# has it in `THUMBS`, and a node's own `thumb` stays "picture"
CARD_PIC = "card"


# an effect that reaches nothing (`unreached`, faint) is
# never built, so it made no picture: its thumbnail is its input — else the
# test card — put through it at a thumbnail's size (`render.unwired_through`)
UNWIRED_PIC = "unwired"


UNWIRED_WORDS = "reaches nothing: its input, or the test card, through it here"


# one fed by nothing (`VNode.unfed`) has no input — the card it is
UNFED_WORDS = f"{FED_BY_NOTHING}: the test card through it here"


THUMB_FAINT = frozenset({SCENE_PIC})     # drawn faint (`ui_graph.FAINT_PIC`)


# a scene's side panel: what it draws, through which camera, and where its picture goes
SCENE_DRAWS = "draws"


SCENE_SEEN_THROUGH = "seen through"


SCENE_GOES_TO = "picture goes to"


SCENE_DRAWS_NOTHING = "nothing wired into geometry: the scene draws nothing"


SCENE_NO_CAMERA = "no camera wired into camera: the default camera"


SCENE_GOES_NOWHERE = "nowhere: its picture is not wired on"


# the ground's node: a source with no entry in the section, so it sits idle
# (off the canvas, in the picker) whenever no wire names it
GROUND_ID = f"render:{GROUND}"


LEAVE_WORDS = "a node mode cable is no row: leave the node to end it (right-click, or the side pane)"


TIP_ROWS = 10              # a bundle's hover lists this many cables, then "+ k more"


EXPAND_TO_EDIT = "expand a node to edit its cables"


NOTHING_TAKES = "nothing on {label} takes it"


def _short(v: float | None) -> str:
    return "not live" if v is None else f"{v:.2f}"


def _loudest(ports: Iterable[VPort]) -> str:
    """The line for the loudest live port of `ports` (by |reading|)."""
    best = max(((p.name, p.live) for p in ports if p.live is not None),
               key=lambda nv: abs(nv[1]), default=None)
    return "nothing live" if best is None else f"> {best[0]} {best[1]:.2f}"


def _count(k: int, noun: str) -> str:
    return f"{k} {noun}{'' if k == 1 else 's'}"


def node_said(n: VNode) -> str:
    """What node `n`'s object says of itself, its first line: a point
    cloud's is its view node's alone (`VNode.said`, set by each build), any
    other's its object's own (`said`)."""
    if is_a(n.ref, "PointCloud"):
        return getattr(n, "said", "")       # (a node made before a reload has none)
    return getattr(n, "said", "") or getattr(n.ref, "said", "") or ""


def summary(n: VNode) -> list[str]:
    """A collapsed node's lines under its title — at most `SUMMARY_LINES`,
    the same number every frame (only the readings move): what it holds
    and how much of it is patched, and its live reading (a device's or the
    analyzer's loudest patched port, a modifier's or an LFO's output, a
    macro's knob)."""
    outs = [p for p in n.ports if p.direction == OUT]
    params = [p for p in n.ports if p.param is not None and p.direction == IN]
    pics = [p for p in n.ports if p.type in RENDER_TYPES and p.type != CAMERA]
    patched = sum(p.patched for p in n.ports)
    lines: list[str]
    if n.kind == "device" and getattr(n.ref, "kind", "") == "audio-in":
        lines = _interface_lines(n)
    elif n.kind in ("device", "source"):
        # "band" here is the plain audio word for one of an analyzer's
        # parts, not the fixture's name
        analyzer = getattr(n.ref, "kind", "") == "analyzer"
        notes = sum((p.addr or "").startswith("tone@") for p in n.ports) if analyzer else 0
        held = _count(len(n.ports) - notes, "band" if analyzer else "port")
        lines = [f"{held}{' and its note' if notes else ''} · {patched} patched",
                 _loudest(p for p in outs if p.patched)]
        if n.layer:
            lines.append(f"{n.layer} layer · {'up' if n.up else 'down'}")
        if n.placeholder:
            lines.append("not set up on this Mac")
        elif n.grey:
            lines.append(n.status.rpartition(" · ")[2] or "not connected")
    elif n.kind in BANK_SCHEMES:
        lines = [f"out {_short(outs[0].live if outs else None)}",
                 f"{_count(len(params), 'knob')} · {sum(p.patched for p in params)} patched"]
    elif n.kind == SEQ:
        lines = [f"{_count(len(outs), 'lane')} · {sum(p.patched for p in outs)} patched",
                 f"{_count(len(params), 'param')} · {sum(p.patched for p in params)} patched"]
    elif n.kind == "modifier":
        m = n.ref
        ins = [a for a in getattr(m, "inputs", ()) if a]
        out = _short(outs[0].live if outs else None)
        lines = [f"{getattr(m, 'kind', 'modifier')} · out {out}",
                 "in " + (", ".join(ins) if ins else "nothing yet"),
                 f"{_count(len(params), 'param')} · {sum(p.patched for p in params)} patched"]
    elif n.kind == "macro":
        knob = next((p for p in n.ports if p.direction == IN), None)
        subs = len(getattr(n.ref, "subs", ()) or ())
        lines = [f"knob {_short(knob.live if knob is not None else None)}",
                 _count(subs, "subscriber")]
    else:                                   # render, output, group
        lines = ([f"{_count(len(params), 'param')} · {sum(p.patched for p in params)} patched"]
                 if params or not pics else [])
        if pics:
            lines.append(_count(len(pics), "picture port"))
        if params:
            lines.append(_loudest(p for p in params if p.patched))
        said = node_said(n)                 # the node's own words
        if said:
            lines.insert(0, said)
        if is_a(n.ref, "SwitchNode"):
            lines.insert(0, switch_pick(n))
        if n.faint:                         # unreached, said first
            lines.insert(0, FED_BY_NOTHING_LINE if n.unfed else REACHES_NOTHING)
    return lines[:SUMMARY_LINES]


def _interface_lines(n: VNode) -> list[str]:
    """An interface node's lines: how many channels it has, how many
    analyzers listen, and why it is grey (`channel_names` is its hover's)."""
    names = channel_names(n)
    lines = []
    if names:
        lines.append(_count(len(names), "channel"))
    lines.append(_count(n.children, "analyzer"))
    if n.grey:
        lines.append(n.status.rpartition(" · ")[2] or "not connected")
    return lines


def switch_pick(n: VNode) -> str:
    """A switch node's pick in words, from its `select` port's reading
    (the canvas says which input passes): "picks in3", "off" — "off" too
    while it reads nothing."""
    port = next((p for p in n.ports if p.param is not None), None)
    live = port.live if port is not None else None
    k = 0 if live is None else round(live * len(SWITCH_PORTS))
    return f"picks in{k}" if 1 <= k <= len(SWITCH_PORTS) else "off"


def bundle_tip(view: View, b: VBundle) -> str:
    """What hovering a bundle of a client's `view` says: "<n> cables:
    <source port> → <param>, …" (each cable's `words`) — the first
    `TIP_ROWS`, then "+ k more" — and its reading."""
    s, d = view.node(b.src), view.node(b.dst)
    head = f"{s.label if s else b.src}  →  {d.label if d else b.dst}"
    noun = "cable" if b.count == 1 else "cables"
    rows = [c.words for c in b.cables[:TIP_ROWS]]
    more = b.count - len(rows)
    body = f"{b.count} {noun}: " + ", ".join(rows) + (f", + {more} more" if more > 0 else "")
    lines = [head, body, f"reading {_short(b.live)}"]
    if b.dormant:
        lines.append("dormant")
    return "\n".join(lines)


NO_REMOVE = "no meta controller here: nothing removed"


PICTURE_NOUNS = {IMAGE: "picture", GEOMETRY: "geometry", MASK: "mask", FIELD: "field",
                 STACK: "stack", CAMERA: "camera"}   # a saved stack inlet


def patch_pins(ports: Iterable[Mapping]) -> tuple[list[dict], list[dict]]:
    """A patch's picture / geometry / mask ports: (inlets, outlets)."""
    ins = [dict(p) for p in ports if isinstance(p, Mapping) and p.get("type") in RENDER_TYPES
           and isinstance(p.get("to"), str)]
    outs = [dict(p) for p in ports if isinstance(p, Mapping) and p.get("type") in RENDER_TYPES
            and isinstance(p.get("from"), str)]
    return ins, outs


SPLICE_ONE = ("{name} has {i} picture inlet{si} and {o} outlet{so}: a splice needs one of "
              "each")


SPLICE_TYPE = "{name}'s pins carry {have}: that cable carries {want}"


def splice_refusal(name: str, ports: Iterable[Mapping], typ: str = IMAGE) -> str | None:
    """Can a patch with `ports` be dropped on a cable of type `typ`
    (a splice)? Exactly one inlet and one outlet, both `typ`; else
    the words why not."""
    ins, outs = patch_pins(ports)
    if len(ins) != 1 or len(outs) != 1:
        return SPLICE_ONE.format(name=name, i=len(ins), si="" if len(ins) == 1 else "s",
                                 o=len(outs), so="" if len(outs) == 1 else "s")
    if ins[0]["type"] != typ or outs[0]["type"] != typ:
        have = " and ".join(dict.fromkeys(str(PICTURE_NOUNS.get(p["type"], p["type"]))
                                          for p in (ins[0], outs[0])))
        return SPLICE_TYPE.format(name=name, have=have, want=PICTURE_NOUNS.get(typ, typ))
    return None


SAME_SIDE = "join an output to an input"


NOT_REMOVABLE = "{label}: the meta controller's, not the patch's (nothing to delete)"


LANE_NO_DELETE = ("a lane always fires an envelope: drag its pin onto another "
                  "envelope's fire to rebind it")


def onto_sides(view: View, c: VCable) -> tuple[str, str]:
    """A cable's two ends as a chooser names them: ("Look-back", "Acid"),
    the input's port on the end when it is not the picture ("Wobble ·
    aux") or the cable is a value's."""
    def side(pin: str) -> tuple[str, str]:
        hit = view.owner(pin)
        if hit is not None:
            return hit[0].label, hit[1].name if hit[1] is not None else ""
        n = view.node(node_of(view, pin))
        return (n.label if n is not None else pin), ""
    src, _ = side(c.src_port)
    dst, port = side(c.dst_port)
    return src, dst + (f" · {port}" if port and port != "image" else "")


def onto_words(view: View, c: VCable) -> str:
    """A cable as a chooser names it: "Look-back → Acid" (`onto_sides`)."""
    src, dst = onto_sides(view, c)
    return f"{src} → {dst}"


# the cable menu's insert ▸ after effects ▸, in this order: (kind, its item)
INSERT_MENU = (("composite", "composite"), ("switch", "switch"), ("delay", "delay"),
               ("resize", "resize"),
               ("cut", "cut"), ("segment", "segment"),
               ("pattern", "faces pattern"))


def choices_words(ports: Iterable[str]) -> str:
    """The inlets a drop asks between, in the pointer's words: "under or
    over"; many, "in1 … in8"."""
    ports = list(ports)
    if len(ports) > 3:
        return f"{ports[0]} … {ports[-1]}"
    return " or ".join(ports)


NO_LIBRARY = "no library: nothing to spawn"


# ---------------------------------------------------------------- the view as JSON
#
# A client's view (`graphview.values`) as JSON, so it crosses the control
# API's transport, and read back equal to it (dataclass equality), with the
# objects it shares still shared: a group's members and a cluster's head are
# nodes of the view, a group's rows its cables. So the document holds three
# tables: every node (the view's own first, in order, then any a group or a
# cluster holds that the view does not), every port (each node's in order,
# then the groups' and the clusters'), every cable (the view's, then the
# rows' others); the view, its groups and clusters name them by index, and
# the view's pins name a port's pin by index where they can. Every
# other value is tagged where JSON would lose what it is (`value_json`): a
# tuple, a set, a non-finite float, a dict, and the reference values
# (`NodeRef`, `RowRef`, …) as ``{"$": <class>, <field>: …}``, each field left
# out where it holds its default.
#
# What a read changes without building the view again is its readings
# (`view_readings`): each node's layer being up, each port's reading and layer,
# each cable's reading, depth, words, dormancy and what node mode holds of
# it, and the view's epoch, landing and layout maps. `readings_diff` is what
# moved between two of them, by table index, and `Held` is a client's copy:
# a whole view, then only what moved (`Surface.graph_json`).

# the reference values by their tag
VALUES = {k.__name__: k for k in (SubRef, NodeRef, RowRef, ModRef, WireRef, NodeWords, LayoutMap)}
# each model class's fields that name a table's entries: "ports", "nodes",
# "node" (one), "rows" (pin → cables)
TABLED = {
    "VNode": {"ports": "ports"},
    "VGroup": {"members": "nodes", "ports": "ports", "rows": "rows"},
    "VCluster": {"head": "node", "members": "nodes", "ports": "ports", "rows": "rows"},
}
NONFINITE = {"inf": math.inf, "-inf": -math.inf, "nan": math.nan}


def _default(f) -> Any:
    if f.default is not MISSING:
        return f.default
    if f.default_factory is not MISSING:
        return f.default_factory()
    return MISSING


def _same(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def _plan(cls: type) -> tuple[tuple[str, str | None, Any], ...]:
    """Class `cls`'s fields as `value_json` and `_model_json` walk them: each
    (name, how its `TABLED` entry names a table, its default or MISSING),
    worked out once a class."""
    got = _PLANS.get(cls)
    if got is None:
        tabled = TABLED.get(cls.__name__, {})
        got = _PLANS[cls] = tuple((f.name, tabled.get(f.name), _default(f)) for f in fields(cls))
    return got


# each class's `_plan`, by the class (a reloaded module's classes are new keys)
_PLANS: dict[type, tuple[tuple[str, str | None, Any], ...]] = {}
# the types JSON holds as they are
_PLAIN = frozenset({str, bool, int, type(None)})


def value_json(x: Any) -> Any:
    """`x` as JSON that `json_value` reads back equal, of the same types."""
    tx = type(x)
    if tx in _PLAIN:
        return x
    if tx is float:
        return x if math.isfinite(x) else {"$": "float", "v": repr(x)}
    if tx is tuple:
        if all(type(v) is str for v in x):
            return {"$": "tuple", "v": list(x)}
        return {"$": "tuple", "v": [value_json(v) for v in x]}
    if tx is list:
        return [value_json(v) for v in x]
    name = tx.__name__
    if VALUES.get(name) is tx:
        out: dict[str, Any] = {"$": name}
        for f, _, d in _plan(tx):
            v = getattr(x, f)
            if type(v) is not type(d) or v != d:
                out[f] = v if type(v) in _PLAIN else value_json(v)
        return out
    if isinstance(x, (bool, int, str)):
        return x
    if isinstance(x, float):
        return value_json(float(x))
    if isinstance(x, list):
        return [value_json(v) for v in x]
    if isinstance(x, tuple):
        return {"$": "tuple", "v": [value_json(v) for v in x]}
    if isinstance(x, (set, frozenset)):
        return {"$": type(x).__name__, "v": [value_json(v) for v in sorted(x, key=repr)]}
    if isinstance(x, dict):
        if all(isinstance(k, str) for k in x):
            return {"$": "dict", "v": {k: value_json(v) for k, v in x.items()}}
        return {"$": "pairs", "v": [[value_json(k), value_json(v)] for k, v in x.items()]}
    raise TypeError(f"GRAPH's view holds a {name}, which has no JSON form")


def json_value(doc: Any) -> Any:
    """What `value_json` wrote, read back."""
    if isinstance(doc, list):
        return [json_value(v) for v in doc]
    if not isinstance(doc, dict):
        return doc
    tag, v = str(doc.get("$")), doc.get("v", ())
    if tag == "float":
        return NONFINITE[v]
    if tag == "tuple":
        return tuple(json_value(x) for x in v)
    if tag == "frozenset":
        return frozenset(json_value(x) for x in v)
    if tag == "set":
        return {json_value(x) for x in v}
    if tag == "dict":
        return {k: json_value(x) for k, x in dict(v).items()}
    if tag == "pairs":
        return {json_value(k): json_value(x) for k, x in v}
    return VALUES[tag](**{k: json_value(x) for k, x in doc.items() if k != "$"})


class Tables:
    """A view's nodes, ports and cables, each once, in the order the
    document's tables hold them (see above); `of` an object's index."""

    def __init__(self, view: View):
        self.nodes: list[VNode] = []
        self.ports: list[VPort] = []
        self.cables: list[VCable] = []
        self.at: dict[int, int] = {}
        for n in view.nodes:
            self._add(self.nodes, n)
        for g in view.groups:
            for n in g.members:
                self._add(self.nodes, n)
        for c in view.clusters:
            for n in (c.head, *c.members):
                self._add(self.nodes, n)
        for n in self.nodes:
            for port in n.ports:
                self._add(self.ports, port)
        for x in (*view.groups, *view.clusters):
            for port in x.ports:
                self._add(self.ports, port)
        for c in view.cables:
            self._add(self.cables, c)
        for x in (*view.groups, *view.clusters):
            for cs in x.rows.values():
                for c in cs:
                    self._add(self.cables, c)

    def _add(self, table: list, x: Any) -> None:
        if id(x) not in self.at:
            self.at[id(x)] = len(table)
            table.append(x)

    def of(self, x: Any) -> int:
        return self.at[id(x)]


def _model_json(x: Any, t: Tables) -> dict[str, Any]:
    """A model object's fields as JSON, its tabled ones by index."""
    at, held = t.at, x.__dict__
    out: dict[str, Any] = {}
    for name, how, d in _plan(type(x)):
        v = held[name]
        if how is not None:
            if how == "node":
                out[name] = at[id(v)]
            elif how == "rows":
                out[name] = {pin: [at[id(c)] for c in cs] for pin, cs in v.items()}
            else:
                out[name] = [at[id(o)] for o in v]
            continue
        tv = type(v)
        if tv is type(d) and v == d:
            continue
        if name == "pins" and tv is tuple and len(v) == 1 and v[0] == getattr(x, "id", None) \
                and isinstance(x, VPort):
            continue                            # what `VPort` makes of none
        out[name] = v if tv in _PLAIN else value_json(v)
    return out


def _pins_json(pins: dict[str, tuple[str, str]], t: Tables) -> list:
    """`View.pins` in order: a pin its port's table entry names, with its
    node and port as that port's own, as [port index, the pin's index in
    its pins]; any other as [pin, node, port]."""
    owner: dict[int, str] = {}
    for n in t.nodes:
        for port in n.ports:
            owner.setdefault(id(port), n.id)
    where = {pin: (i, k) for i, port in enumerate(t.ports) for k, pin in enumerate(port.pins)}
    out: list = []
    for pin, (nid, pid) in pins.items():
        hit = where.get(pin)
        port = t.ports[hit[0]] if hit is not None else None
        if hit is not None and port is not None and port.id == pid and owner.get(id(port)) == nid:
            out.append([hit[0], hit[1]])
        else:
            out.append([pin, nid, pid])
    return out


def _json_pins(doc: list, nodes: list[VNode], ports: list[VPort]) -> dict[str, tuple[str, str]]:
    owner: dict[int, str] = {}
    for n in nodes:
        for port in n.ports:
            owner.setdefault(id(port), n.id)
    out: dict[str, tuple[str, str]] = {}
    for e in doc:
        if isinstance(e[0], int):
            port = ports[e[0]]
            out[port.pins[e[1]]] = (owner[id(port)], port.id)
        else:
            out[e[0]] = (e[1], e[2])
    return out


def _json_model(cls: type, doc: dict[str, Any], nodes: list, ports: list, cables: list) -> Any:
    tabled = TABLED.get(cls.__name__, {})
    kw: dict[str, Any] = {}
    for k, v in doc.items():
        how = tabled.get(k)
        if how == "ports":
            kw[k] = [ports[i] for i in v]
        elif how == "nodes":
            kw[k] = [nodes[i] for i in v]
        elif how == "node":
            kw[k] = nodes[v]
        elif how == "rows":
            kw[k] = {pin: [cables[i] for i in cs] for pin, cs in v.items()}
        else:
            kw[k] = json_value(v)
    return cls(**kw)


def view_json(view: View, tables: Tables | None = None) -> dict[str, Any]:
    """A client's `view` as JSON (see above). Refused for the engine's own
    view, whose `spec` and refs are live objects."""
    if view.spec is not None:
        raise TypeError("the engine's own view has no JSON form: send its values (graphview.values)")
    t = tables if tables is not None else Tables(view)
    head: dict[str, Any] = {}
    for f in fields(view):
        v = getattr(view, f.name)
        if f.name in ("nodes", "cables"):
            head[f.name] = len(v)               # the first entries of the tables
        elif f.name in ("groups", "clusters"):
            head[f.name] = [_model_json(x, t) for x in v]
        elif f.name == "pins":
            head[f.name] = _pins_json(v, t)
        elif not _same(v, _default(f)):
            head[f.name] = value_json(v)
    return {"nodes": [_model_json(n, t) for n in t.nodes],
            "ports": [_model_json(p, t) for p in t.ports],
            "cables": [_model_json(c, t) for c in t.cables],
            "view": head}


def from_view_json(doc: dict[str, Any]) -> tuple[View, Tables]:
    """The view `view_json` wrote, and its tables (`Tables`, in the
    document's order): what `Held` applies readings to."""
    ports = [_json_model(VPort, d, [], [], []) for d in doc["ports"]]
    nodes = [_json_model(VNode, d, [], ports, []) for d in doc["nodes"]]
    cables = [_json_model(VCable, d, [], [], []) for d in doc["cables"]]
    head = dict(doc["view"])
    kw: dict[str, Any] = {"nodes": nodes[:head.pop("nodes")], "cables": cables[:head.pop("cables")],
                          "groups": [_json_model(VGroup, g, nodes, ports, cables)
                                     for g in head.pop("groups", ())],
                          "clusters": [_json_model(VCluster, c, nodes, ports, cables)
                                       for c in head.pop("clusters", ())],
                          "pins": _json_pins(head.pop("pins", ()), nodes, ports)}
    view = View(**kw, **{k: json_value(v) for k, v in head.items()})
    t = Tables.__new__(Tables)
    t.nodes, t.ports, t.cables = nodes, ports, cables
    t.at = {id(x): i for table in (nodes, ports, cables) for i, x in enumerate(table)}
    return view, t


def _num(x: Any) -> Any:
    return x if not isinstance(x, float) or math.isfinite(x) else value_json(x)


def view_readings(view: View, t: Tables) -> tuple:
    """What a read moves without building `view` again (see above), as
    values compared cheaply: (the head as JSON, each node's up, each port's
    (reading, up), each cable's (reading, depth, words, dormant))."""
    head = {"epoch": view.epoch, "landing": value_json(view.landing),
            "layouts": value_json(view.layouts)}
    return (head, tuple(n.up for n in t.nodes),
            tuple((_num(p.live), p.up) for p in t.ports),
            tuple((_num(c.live), _num(c.depth), c.label, c.dormant) for c in t.cables))


def readings_diff(was: tuple | None, now: tuple) -> dict[str, Any]:
    """What moved from `view_readings` `was` to `now` (all of `now` when `was` is
    None), as JSON: ``head`` when it moved, and ``up``, ``ports``, ``cables``
    each a list of [index, …its values]."""
    out: dict[str, Any] = {}
    if was is None or was[0] != now[0]:
        out["head"] = now[0]
    for k, key in ((1, "up"), (2, "ports"), (3, "cables")):
        old = was[k] if was is not None else None
        got = [[i, *(v if isinstance(v, tuple) else (v,))] for i, v in enumerate(now[k])
               if old is None or old[i] != v]
        if got:
            out[key] = got
    return out


def apply_readings(view: View, t: Tables, doc: dict[str, Any]) -> None:
    """Readings `readings_diff` wrote, onto `view` (its tables `t`), in place."""
    head = doc.get("head")
    if head is not None:
        view.epoch = head["epoch"]
        view.landing = json_value(head["landing"])
        view.layouts = json_value(head["layouts"])
    for i, up in doc.get("up", ()):
        t.nodes[i].up = up
    for i, live, up in doc.get("ports", ()):
        p = t.ports[i]
        p.live, p.up = json_value(live), up
    for i, live, depth, label, dormant in doc.get("cables", ()):
        c = t.cables[i]
        c.live, c.depth, c.label, c.dormant = json_value(live), json_value(depth), label, dormant


class Held:
    """GRAPH's view as a client in another process holds it, from the
    engine's answers to its reads (`Surface.graph_json`): `since` is what
    it holds, said with each read; `take(answer)` the view after the
    answer, the same object while its shape holds (its readings moved in
    place) and a new one when the engine sends the whole view again."""

    def __init__(self) -> None:
        self.view: View | None = None
        self.tables: Tables | None = None
        self.shape: int | None = None
        self.serial: int | None = None

    def since(self) -> list[int] | None:
        if self.view is None or self.shape is None or self.serial is None:
            return None
        return [self.shape, self.serial]

    def take(self, doc: Any) -> View | None:
        if not isinstance(doc, dict):
            self.view = self.tables = None
            return None
        if "view" in doc:
            self.view, self.tables = from_view_json(doc["view"])
        elif doc.get("shape") != self.shape or self.view is None or self.tables is None:
            self.view = self.tables = None      # what it answered is of a view not held
            return None
        elif "readings" in doc:
            apply_readings(self.view, self.tables, doc["readings"])
        self.shape, self.serial = doc["shape"], doc["serial"]
        return self.view
