"""The GRAPH page's model: both graphs as one set of nodes,
ports and cables, built from the live objects and drawn by ui_graph.py.

Nothing here draws. `build` reads the binding
table (`routing.Bindings`: the routes, the desk / pad / key rows, the
macros, the modifiers), the registry (every param a cable can reach), the
Router (the source lanes' names and readings, the LFOs, the loops `modgraph`
keeps off), the device registry (`devices.DeviceRegistry`: one node per
listed device, its ports its `Device.sources` in their port groups) and
the render graph the renderer last built (`graph.Graph`: its nodes, their
typed ports and the edges between them), and returns a `View`. The page
rebuilds it whenever any of those changes (`key`), and `refresh` moves
only the readings each frame. One table, two views: the ROUTING page and
this one read the same rows, so an edit on either is on both next frame.

**Nodes** (`VNode.kind`, the design's §3):

- ``device`` — one per listed device, by role (``device:<role>``), grey
  while it is not connected (its cables dormant); a device with `layers`
  one per layer (*apc40* and *apc40 (SHIFT)*,
  ``device:<role>/global``, `device_nodes`); a role the registry has no
  device for, a grey placeholder of that id (its cables waiting);
  ``source`` — the
  keys, which are no device; ``analyzer`` — one port per band lane, drawn under
  its interface's node (``audio-in``, `VCluster`) while that is unfolded;
- ``lfo`` — each LFO (``lfo.<n>``), its knobs (`lfo.<n>.*`) as input
  ports and its lane as the output; ``env`` — each envelope
  (``env.<n>``), the same way; ``seq`` — the step sequencer (one node,
  ``seq``): its params as inputs and a trigger output per lane
  (``seq:<l>``), each bound lane's envelope drawn as a ``lane`` cable into
  that envelope's ``fire``; ``modifier`` (``mod.<n>``) — its inputs, its params, its lane; ``macro`` (``macro.<n>``) — a
  bus: its knob in, one output, its subscribers as cables;
- ``render`` / ``output`` — the wired frame's nodes: one per
  name the loadable patch's section says, by an entry or a wire's end, in the
  owner's ids (``render:<id>``: ``render:scene``, ``render:hands.1.guide``,
  ``render:lookback``, ``render:acid.2`` …; an effect's slots
  are its own node's ports), titled in the
  owner's words (`label_of`, `LABELS`) and hovered by what each is
  (`hover_of`, `HOVERS`), their ports a wired frame's (`graph.WIRED_TAKES`,
  ``rin:lookback/capture``) and, as input ports, the params of the node
  that owns them (read off the param's id for an id-rule node, an effect
  and any keyed node's black is clear, `view.node_owner`; `OWNERS` for the
  other kinds); ``render:output.all`` and each
  window ``render:output.<n>`` always; a node the section
  declares or wires that reaches nothing (`unreached`) ``faint``
  ("reaches nothing");
- ``channel`` — the eight media channels (``render:channel.<c>``), always, each with its picture out and its `channel.<c>.*` params;
  one with no cable is idle (not drawn until picked);
- ``group`` — a node per group of params no render node owns
  (``group:tempo``, ``group:master`` …).

**Ports** (`VPort`): a source port has one pin (``out:<address>``); a
param port has a ``base:<pid>`` stub (the setters: desk, pad and key
rows, a macro's base subscriber — many, last touch wins) and a
``mod:<pid>`` stub (the one performer under the referee), and a
``depth:<pid>`` stub while a route lands on it (a macro's depth
subscriber scales that route); a modifier's inputs are ``in:<id>.<k>``,
a macro's output ``bus:<id>``, a render node's ports ``rin:<node>/<port>``
and ``rout:<node>``; every node's single in / out stub (where
its bundles end while it is collapsed) ``nin:<node>`` / ``nout:<node>``.
Pins are strings; the page maps them to the widget's integer ids.

**Collapsed nodes and bundles**: `summary` is a collapsed
node's lines (five at most); `wiring` folds the value / trigger cables
between two collapsed nodes into one `VBundle`, and leaves an expanded
node's cables on their own ports, merging where they reach a collapsed
node's stub; `land_choices` is the picker a drag onto a stub opens.

**Cables** (`VCable.kind`): ``route`` (one per performer row, `ref` the
`Binding`, into ``mod``), ``setter`` (a desk / pad / key row, into
``base``), ``sub`` (a macro subscriber, into ``base`` or ``depth``,
`ref` (macro id, `Sub`)), ``input`` (a modifier's input), ``render`` (a
wire of the section, `ref` its `graph.Wire`, or a bus cable
of the meta controller's, ``rout:output.all.<port>`` into a window's same port, `ref`
its `graph.bus_wire`, drawn while the loadable patch has not cut it and the
section does not wire that port itself), ``lane`` (a
sequencer lane's envelope binding, `ref` (lane, envelope id) — no row:
dragging a lane's pin onto an envelope's ``base:env.<n>.fire`` rebinds it,
and it cannot be deleted). A route's `scale`
and its `when` gate are said on the cable (`label`), not drawn: a param
has no output pin. Sink rows are not drawn.

**Layout** (`home`): positions live in two maps — the
loadable patch's (`loadable.LAYOUT_KEY`) for the nodes a loadable patch holds (modifiers,
macros, the render nodes and their params, a patch group's node,
the LFOs, the envelopes, the sequencer) and the meta controller's (`meta.layout`)
for its own nodes (devices, sources, the analyzer, the outputs, a shared meta group's node). An
unplaced node is laid out by the page (`ui_graph_layout`). A node with nothing
in and nothing out (`VNode.idle`: an unused macro, an unpatched LFO, a group
node no cable reaches, a lost device with no rows) is not drawn until it is
wired or picked onto the canvas.

**The model as values**: the types (`VNode`, `VCable` …) and the words on
pins are `graphmodel`'s, re-exported here. A client holds the view as values
(`values`: each `ref` a `graphmodel` value), its readings moved each frame
(`refresh_values`); `Surface.graph` hands it out.

Imports `routing`, `params`, `graph`, `modgraph`, `modifiers` — the device
registry is handed in and read through `devices.Device`'s protocol
(`role`, `kind`, `status`, `sources`, `schemes`), so of
`devices.py` only its `SCHEME_ROLE` table is imported — and never imgui (tests/panel/test_import_walls.py
holds it)."""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Callable, Container, Iterable, Mapping
from dataclasses import dataclass, field, fields, replace
from typing import Any

from . import crops, groupmeta, modbank, modgraph, patches, undo
from . import envelope as envmod
from . import graph as rgraph
from . import learn as learnmod
from . import modifiers as modmod
from . import sequencer as seqmod
from .devices import SCHEME_ROLE
from .framewords import (
    COVER_PIN,
    DEPTH_PIN,
    DREAM_GROUP,
    DREAM_KEY,
    DREAM_LEVEL,
    DREAM_SIZE,
    HANDS_ALPHA,
    HANDS_GROUP,
    LB_GROUP,
    overlay_composites,
)
from .graphmodel import (  # noqa: F401 — the model's words, re-exported  # noqa: F401 — re-exported
    BAND_AIR,
    BANK_SCHEMES,
    BANK_WORDS,
    BASE,
    CABLE_KINDS,
    CABLE_STARTERS,
    CARD_PIC,
    COL_W,
    DEPTH,
    EXPAND_TO_EDIT,
    FEEDBACK_FEEDS_NOTHING,
    FIELD,
    FRAME_VKINDS,
    GAP,
    GEOMETRY,
    GROUND_ID,
    GROUP_IN,
    GROUP_OUT,
    HEAD_H,
    IMAGE,
    IN,
    INSERT_MENU,
    KINDS,
    LANE_NO_DELETE,
    LEAVE_WORDS,
    MASK,
    MASK_PIC,
    META_GROUP,
    META_SECTION,
    MOD,
    NO_LIBRARY,
    NO_REMOVE,
    NODE_MODE,
    NODE_MODE_HOLDS,
    NODE_MODE_RGB,
    NOT_REMOVABLE,
    NOTHING_TAKES,
    OUT,
    OUT_PINS,
    PATCH_SECTION,
    PICTURE,
    PICTURE_NOUNS,
    REACHES_NOTHING,
    RENDER_TYPES,
    ROW_H,
    SAME_SIDE,
    SCALE,
    SCENE_DRAWS,
    SCENE_DRAWS_NOTHING,
    SCENE_GOES_NOWHERE,
    SCENE_GOES_TO,
    SCENE_NO_CAMERA,
    SCENE_PIC,
    SCENE_SEEN_THROUGH,
    SEQ,
    SPLICE_ONE,
    SPLICE_TYPE,
    STARTERS,
    STUB_IN,
    STUB_OUT,
    SUMMARY_LINES,
    THUMB_FAINT,
    TIP_ROWS,
    TRIGGER,
    TYPES,
    UNFED_WORDS,
    UNWIRED_PIC,
    UNWIRED_WORDS,
    VALUE,
    WINDOW_PIC,
    ModRef,
    NodeRef,
    NodeWords,
    RowRef,
    SubRef,
    VBundle,
    VCable,
    VCluster,
    VGroup,
    View,
    VNode,
    VPort,
    WireRef,
    _count,
    _loudest,
    _short,
    by_section,
    channel_names,
    choices_words,
    class_names,
    folded,
    folded_clusters,
    group_of,
    group_picture,
    group_pin,
    is_a,
    is_group_pin,
    is_output,
    is_stub,
    leaves,
    mask_words,
    meta_group_id,
    meta_group_patch,
    node_of,
    onto_sides,
    onto_words,
    patch_pins,
    pin_kind,
    readings,
    real_pin,
    region,
    row_key,
    sections,
    splice_refusal,
    stub_in,
    stub_node,
    stub_out,
    stub_pin,
    summary,
    switch_pick,
    view_group_of_pin,
    visible,
    voice_of,
    wiring,
)
from .graphmodel import (
    FED_BY_NOTHING_LINE as FED_BY_NOTHING,  # noqa: F401 — read as graphview.FED_BY_NOTHING
)
from .graphmodel import scene_links as graphmodel_links
from .groupwords import group_title
from .nodespec import (  # noqa: F401 — read as graphview.GRIP_KINDS
    GRIP_KINDS,
    POSE_KINDS,
)
from .params import NODE_PADS, PATCH_GROUPS, Kind, Param, Registry, rename_keys, switch_id
from .routing import (
    MOD_OPS,
    PAIR_SCHEME,
    SAVE_PARAM,
    Binding,
    Bindings,
    Macro,
    Owned,
    Router,
    Sub,
    base_refusal,
    base_scheme,
    base_sub,
    is_continuous,
    is_macro,
    is_meta_row,
    meta_refusal,
    meta_row_refusal,
    row_words,
)
from .schema import group_number
from .view import (
    CAMERA_KIND,
    INSTANCES_KIND,
    PATTERN_KIND,
    SHAPE,
    SHAPE_KIND,
    node_owner,
)

MISSING = "missing"          # a group node for the cables' targets no registry holds
LANE_ENVS = envmod.LANE_ENVS      # the lanes' own envelopes, never deleted


# the LFO's knobs, in the order its node lists them (modgraph.py's ports)
LFO_KNOBS = modgraph.LFO_KNOBS
# setter ops that move a param in steps or fire it: a trigger cable
TRIGGER_OPS = ("fire", "toggle", "step", "set", "momentary", "hold")


# ---------------------------------------------------------------- the model


def node_mode_cable(player: int, src: str, dst: str, control: str, param: str,
                    *, dormant: bool = False, live: float | None = None,
                    addr: str | None = None, ref: Any = None) -> VCable:
    """One node mode cable (a kind of its own, in `ui_graph.KIND_COLOURS`,
    labelled): a row the loadable patch's node mode derives (`nodemode.fill`), from pin
    `src` to pin `dst`. `dormant`: the player is on the other `Deck`, so the cable
    is drawn and does nothing. `build` puts these in the view, `ref` (the desk's role,
    the row), and nothing deletes one: leaving the node does."""
    said = f"node mode: player {player}, {control} → {param}"
    return VCable(f"node:{src}>{dst}", src, dst, VALUE, ref=ref, live=live, kind=NODE_MODE,
                  dormant=dormant, off=dormant, addr=addr,
                  label=f"{said}, on the other Deck" if dormant else said)


# ---------------------------------------------------------------- params → render nodes


def _output_owner(pid: str, ctx: _Ctx) -> str | None:
    seg = pid.split(".")
    if len(seg) >= 3 and seg[:2] == ["output", rgraph.CANVAS]:
        return rgraph.CANVAS            # `output.canvas.*` on the Canvas node
    if len(seg) >= 3 and seg[0] == "output" and seg[1].isdigit():
        return f"output.{seg[1]}"
    return None


# a param's group → the canvas node that owns it, for the kinds whose
# params are not `<node id>.<key>` (a node of an id-rule kind — the shape's
# `shape.1.*`, the pattern's, a camera's, an instancing node's — an effect,
# and a keyed node's black is clear, is read off its id: `view.node_owner`):
# a rule over the param id (an output's number). A group not listed has no
# render node: a node per group (`group:<group>`)
# DEBT: canvas-and-output-ownership-tables
OWNERS: dict[str, str | Callable[[str, _Ctx], str | None]] = {
    "output": _output_owner,
}


@dataclass
class _Ctx:
    names: set[str] = field(default_factory=set)          # the render graph's node names


def owner_id(p: Param, ctx: _Ctx) -> str | None:
    """The render node (`render:<name>`) param `p` is of, read off its id and
    group (`node_owner`, `OWNERS`), in this graph or not; None: none."""
    name = node_owner(p.id)
    if name is not None:
        name = canvas_node(name)        # (a slot's black is clear is on its effect's node)
    if name is None:
        rule = OWNERS.get(p.group)
        if rule is None:
            return None
        name = rule(p.id, ctx) if callable(rule) else rule
    return None if name is None else f"render:{name}"


# ---------------------------------------------------------------- reading

def reading(router: Router | None, addr: str, feeds=None) -> float | None:
    """A source address's 0–1 reading this frame, None while not live —
    from the Router's fed vectors (`feeds`: `Router.feeds`, which a caller
    reading many addresses looks up once)."""
    if router is None or not addr:
        return None
    scheme, i = router.lane(addr)
    vec = (router.feeds if feeds is None else feeds).get(scheme)
    if vec is None or not 0 <= i < len(vec):
        return None
    try:
        u = float(vec[i])
    except (TypeError, ValueError):
        return None
    return None if math.isnan(u) else u


def _norm(p: Param | None) -> float | None:
    if p is None:
        return None
    try:
        u = float(p.eff_norm)
    except Exception:  # noqa: BLE001 — a param that cannot say its value reads as not live
        return None
    return u if math.isfinite(u) else None


def _value(p: Param | None, default: float = 1.0) -> float:
    if p is None:
        return default
    try:
        v = float(p.value)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


# ---------------------------------------------------------------- build

def bank_of(router: Router | None, scheme: str):
    """The modulator bank (modbank.Bank) of `scheme` the router steps, or
    None: ``lfo`` is also `Router.lfos` (the callers that hand it in
    alone)."""
    if router is None:
        return None
    d = getattr(router, "__dict__", {})
    bank = (d.get("banks") or {}).get(scheme)
    if bank is None and scheme == "lfo":
        bank = d.get("lfos")
    return bank


# the param each bank's voice always declares: a bare registry's voices
BANK_PROBE = {"lfo": "depth", "env": "fire"}


def bank_ids(router: Router | None, reg: Registry, scheme: str) -> list[int]:
    """A bank's voice ids (1-based, ascending): the router's bank's, else
    every ``<scheme>.<n>.<probe>`` the registry holds. A list, not a count —
    ids keep their gaps when a voice is removed."""
    ids = getattr(bank_of(router, scheme), "ids", None)
    if callable(ids):
        try:
            return list(ids())
        except TypeError:
            pass
    probe = BANK_PROBE.get(scheme, "depth")
    return [n for n in range(1, modbank.MAX_ID + 1) if f"{scheme}.{n}.{probe}" in reg]


def _lfo_ids(router: Router | None, reg: Registry) -> list[int]:
    """The LFOs' ids (`bank_ids`)."""
    return bank_ids(router, reg, "lfo")


def has_sequencer(router: Router | None, reg: Registry) -> bool:
    """Is there a step sequencer to draw: the router steps one, or the
    registry holds its params."""
    return (router is not None and getattr(router, "__dict__", {}).get("sequencer")
            is not None) or f"{seqmod.GROUP}.run" in reg


def seq_lanes(reg: Registry) -> list[tuple[int, int, bool, bool]]:
    """Each sequencer lane's envelope binding as (0-based lane, the 1-based
    envelope id its steps fire — ``seq.<l>.env`` — whether any of its steps
    is on, whether it is muted), read off the registry."""
    out = []
    for li in range(seqmod.LANES):
        p = reg.get(f"{seqmod.GROUP}.{li + 1}.env")
        if p is None:
            continue
        try:
            env = round(float(p.value))
        except (TypeError, ValueError):
            continue
        on = any(bool(getattr(reg.get(f"{seqmod.GROUP}.{li + 1}.{s + 1}"), "value", False))
                 for s in range(seqmod.STEPS))
        mute = reg.get(f"{seqmod.GROUP}.{li + 1}.mute")
        out.append((li, env, on, bool(mute.value) if mute is not None else False))
    return out


def seq_running(reg: Registry) -> bool:
    p = reg.get(f"{seqmod.GROUP}.run")
    return bool(p.value) if p is not None else False


def _lane_key(router: Router | None, addr: str) -> tuple | str:
    """What two addresses naming one lane share (`hand:7` and
    `hand:right.y`): (scheme, index), else the address itself."""
    if router is None:
        return addr
    scheme, i = router.lane(addr)
    return (scheme, i) if i >= 0 else addr


def _modifiers(table: Bindings) -> list:
    mods = getattr(table, "modifiers", None) or ()
    return list(mods.values() if isinstance(mods, dict) else mods)


def _device_schemes(devices) -> tuple[dict[str, Any], str | None]:
    """scheme → the device whose rows / lanes it is, and the MIDI role
    whose rows are unqualified."""
    out: dict[str, Any] = {}
    midi_first = None
    if devices is None:
        return out, None
    roles = getattr(devices, "midi_roles", None)
    try:
        midi = list(roles()) if roles is not None else []
    except Exception:  # noqa: BLE001
        midi = []
    midi_first = midi[0] if midi else None
    for d in devices:
        if getattr(d, "kind", "") == "midi":
            continue
        for s in (*getattr(d, "schemes", ()), *getattr(d, "feeds", ())):
            out.setdefault(s, d)
    return out, midi_first


def device_node(d) -> tuple[VNode, list]:
    """One listed device as a node (``device:<role>``) and the source ports
    it draws (`Device.sources`, value and trigger lanes; a point cloud is
    no lane), in their port groups. Grey while not connected.
    The base of `device_nodes`, which makes a device with
    `layers` one node per layer from it."""
    role = str(getattr(d, "role", "") or "")
    try:
        status = str(d.status)
    except Exception as e:  # noqa: BLE001 — a status line never takes the page down
        status = f"error: {e}"
    node = VNode(f"device:{role}", "device", role, grey=not status.startswith("connected"),
                 status=f"{getattr(d, 'kind', '')} · {status}", ref=d)
    try:
        ports = [p for p in d.sources if p.kind in (VALUE, TRIGGER)]
    except Exception:  # noqa: BLE001
        ports = []
    return node, ports


# ---------------------------------------------------------------- controllers
#
# A device with `layers` (the first MIDI role's APC40: "preset", "global")
# is **one node per layer** (decision 12): *apc40* — the patch layer's
# rows and the invariant ones (SHIFT, the crossfader, the bank pads,
# transport, tap: `Bindings.is_invariant`), whose controls are ports on this
# node only — and *apc40 (SHIFT)* (``device:<role>/global``), the global
# layer's rows. Each port is lit while its layer is up — the table's latch,
# the one `MidiIO` reads (`Bindings.layer_of(role)`) — and each row's cable
# leaves the node of the layer it belongs to. Presentation only: no row,
# no home, no layer changes here. A row whose role the registry has no
# device for draws from a grey placeholder ``device:<role>``.

PATCH_DESK_LAYER, GLOBAL_LAYER = "preset", "global"
# what a layer's node is called after the device's role ("apc40 (SHIFT)")
LAYER_LABEL = {GLOBAL_LAYER: "SHIFT"}
# the desk's port groups (`Port.group` is the profile's control kind), in
# the order a desk node lists them; the invariant controls first, as their
# own group, on the device's first node only
INVARIANT = "invariant"
DESK_GROUPS = (INVARIANT, "track knobs", "device knobs", "knobs", "faders", "clip grid",
               "buttons")
# a role-less row's role when no listed device publishes its scheme: the
# meta controller's usual name for the kind behind it; a
# scheme not here is a role of its own (an OSC device's scheme is its role)
# — `SCHEME_ROLE`, devices.py's (imported above)
# schemes that are no device's: the keyboard, the built-in lanes, the modifiers
NO_DEVICE = ("key", "lane", "lfo", "env", SEQ, modmod.SCHEME)
PLACEHOLDER_STATUS = ("not set up on this Mac: its cables wait for it. "
                      "it is listed once it is plugged in")


def desk_group(group: str, label: str, invariant: bool = False) -> str:
    """A desk port's group on its node: ``invariant`` for an invariant
    control; else the profile's control kind (`Port.group`) as a plural,
    the knobs split by Akai's name ("track knob 3", "device knob 1")."""
    if invariant:
        return INVARIANT
    if group == "knob":
        low = label.lower()
        return ("track knobs" if low.startswith("track knob") else
                "device knobs" if low.startswith("device knob") else "knobs")
    return {"fader": "faders", "grid": "clip grid", "button": "buttons"}.get(group, group)


def hand_group(port) -> str:
    """A hands port's group (the design's axes, pinches, grab, dance):
    `hands/device.py`'s groups, its ``switches`` told apart by address —
    a grab is ``<side>.grab``, every other switch a pinch."""
    g = getattr(port, "group", "") or ""
    if g == "switches":
        return "grab" if str(getattr(port, "name", "")).endswith(".grab") else "pinches"
    return g


def _invariant(table, addr: str) -> bool:
    """Is the control `addr` names invariant on its desk (SHIFT, or the
    control of an enabled layer-None row)? False for anything else."""
    fn = getattr(table, "is_invariant", None)
    if fn is None:
        return False
    try:
        return bool(fn(Binding(addr, "")))
    except Exception:  # noqa: BLE001 — a malformed address is no control
        return False


def _desk_order(rows: list) -> list:
    rank = {g: i for i, g in enumerate(DESK_GROUPS)}
    return sorted(rows, key=lambda r: rank.get(r[1], len(rank)))     # stable: layout order


KINECT_CLOUD = "Kinect point cloud"
# the depth sensors' device kinds, and each one's node title
SENSOR_TITLES = {"kinect": "Kinect", "kinect2": "Kinect v2"}


def kinect_label(d, how_many: int = 1) -> str:
    """A depth sensor's node title: "Kinect" (or "Kinect v2"), and with more than one
    of its kind, "Kinect <role>" (its role is the entry's, `room` in the demo patch: it
    is not what the sensor is)."""
    title = SENSOR_TITLES.get(getattr(d, "kind", ""), "Kinect")
    return title if how_many < 2 else f"{title} {getattr(d, 'role', '')}".rstrip()


def device_nodes(d, table=None) -> list[tuple[VNode, list]]:
    """A listed device as its nodes, each with the ports it draws as
    ``(Port, group, layer)``. A device with fewer than two `layers` is one
    node (`device_node`); one with layers is a node per layer — the first
    (``device:<role>``) every port, the invariant controls among them
    (layer "": lit on every layer), the others (``device:<role>/<layer>``)
    every port but the invariant controls. A desk's ports take
    `desk_group`'s groups, the hands' `hand_group`'s."""
    node, ports = device_node(d)
    kind = getattr(d, "kind", "")
    if kind == "hands":
        return [(node, [(p, hand_group(p), "") for p in ports])]
    if kind != "midi":
        return [(node, [(p, p.group, "") for p in ports])]
    try:
        layers = tuple(getattr(d, "layers", ()) or ())
    except Exception:  # noqa: BLE001
        layers = ()
    if len(layers) < 2:
        return [(node, _desk_order([(p, desk_group(p.group, p.label), "") for p in ports]))]
    inv = {p.address: _invariant(table, p.address) for p in ports}
    node.layer, node.role = layers[0], node.label
    out = [(node, _desk_order([(p, desk_group(p.group, p.label, inv[p.address]),
                                "" if inv[p.address] else layers[0]) for p in ports]))]
    for layer in layers[1:]:
        n = VNode(f"{node.id}/{layer}", "device",
                  f"{node.label} ({LAYER_LABEL.get(layer, layer)})", grey=node.grey,
                  status=node.status, ref=d, layer=layer, role=node.label)
        out.append((n, _desk_order([(p, desk_group(p.group, p.label), layer)
                                    for p in ports if not inv[p.address]])))
    return out


def _port_type(kind: str) -> str:
    return TRIGGER if kind == TRIGGER else VALUE


# ---------------------------------------------------------------- the wired frame
#
# The loadable patch's graph is a wired frame: every node of the picture,
# the shape to the outputs, is a name of the section's entries or wires, in
# the owner's ids. The canvas draws the section itself: a
# node per name (`frame_names`), a cable per wire, All outputs and each
# window always, the eight
# channels (idle while unwired) and the look's camera. Each node's `ref` is the
# render node the renderer built for that name, else a stand-in of its
# kind (`_stand_in`: never built into a graph, never run), so its
# side panel and its page are its kind's whatever was built. A node the
# section declares or wires that reaches no sink (`unreached`) is drawn
# faint, "reaches nothing", its wires in, so it can be wired on. Nothing
# of the old frame's plumbing (`frame`, `fx`, `grounded`, `capture`, the
# pipelines' composites and ends) is drawn: none of it is a node.


def needs_input(n) -> str:
    """What a node fed by nothing takes into its input, for its hover:
    "a field" (Waveform, Combine …) or "a picture"."""
    name = n.id.partition(":")[2]
    takes = rgraph.effect_ports(rgraph.effect_of(name) or name)[1].get("image")
    return "a field" if takes == rgraph.FIELD else "a picture"

# a node's title by its kind …
LABELS: dict[str, str] = {
    "scene": "Scene", "shape": "Shape", "hands": "Hands",
    "guide": "Hands guide", "cloud": "Point cloud",
    "pattern": "Faces pattern",
    "channel": "Channel", "composite": "Composite", "switch": "Switch", "delay": "Delay",
    "resize": "Resize", "slot": "slot",
    "matte": "Matte", "cut": "Cut", "segment": "Segment", "handmask": "Hand mask",
    "bodymask": "Body mask", "camera": "Camera", INSTANCES_KIND: "Instances",
    "output": "Output", rgraph.ALL_OUTPUTS: "All outputs", rgraph.GROUND: "Ground",
    rgraph.CANVAS: "Canvas",
}
# … and its hover, one line (an effect says its file's own `@tip` when it
# has one)
HOVERS: dict[str, str] = {
    "shape": "The polytope. Its faces show the faces pattern, or the picture wired into faces.",
    "scene": ("A picture of the world: draws what is wired into its geometry, through the "
              "camera wired into its camera (none: the default camera)."),
    "camera": ("A camera in the world: where it stands and how it looks, and how wide it "
               "sees. Its orbit places it about a target. Wire it into a scene's camera."),
    "hands": ("The tracked hands as geometry: wire them into a scene — the main scene, or a "
              "scene of their own laid over a picture (starters ▸ hands over)."),
    "guide": ("The hands' labels and tethers, drawn by its own controls, to lay over a "
              "picture last."),
    "cloud": ("Points from the cloud device you pick for it — a shape with only "
              "vertices: wire it into a scene to see it."),
    INSTANCES_KIND: ("Copies of the shape or point cloud wired into it, laid out in a grid, "
                     "a ring or a 3D lattice and moving as one: wire it into a scene in "
                     "the geometry's place."),
    "pattern": ("What the faces show unless a picture is wired into them, and its media "
                "layer."),
    "channel": "A clip, still or live feed.",
    "effect": "An effect: its knobs, on the picture wired into its image.",
    "slot": "One more picture through the same effect, with its knobs.",
    "composite": "Lays one picture over another.",
    "switch": "Picks one of eight.",
    "delay": "Last frame's picture; and, at its Depth, the frames before it, a stack Read and Trail take.",
    "resize": "A crop at its own size.",
    "matte": ("Makes a mask of its picture — by brightness, coverage or a keyed hue. Wired "
              "where a picture goes, the mask shows white where it passes."),
    "cut": ("Cuts its picture by a mask: the picture where the mask passes, see-through "
            "elsewhere. Lay it over another picture to show that one through the hole."),
    "segment": ("Cuts its picture into a foreground and a background — a person, or what "
                "moves — with the matte between them as a mask."),
    "handmask": ("A mask of the shape your two thumbs and index fingers make on screen. "
                 "Wire hands into it, and it into a cut's mask."),
    "bodymask": ("A mask of the shape a person's hands and feet (or other joints) make on "
                 "screen, from the body fitted to a point cloud. Wire a cloud into it, and it "
                 "into a cut's mask."),
    "echo": "The k-th newest look-back frame.",
    "output": "A window: shows the one picture wired into it.",
    rgraph.ALL_OUTPUTS: ("The meta controller's bus: a window shows it by a cable from here, unless the "
                         "patch cuts that cable or wires that port itself."),
    rgraph.CANVAS: ("The picture behind this page's nodes: output 1's, until a picture is "
                    "wired into it. Its rows show it, fade it and fit it to the page."),
    # `ground`, a source with no render node, drawn so its wires can be seen and deleted
    rgraph.GROUND: ("A window's background where nothing is drawn — the clear colour, or "
                    "see-through in overlay: wired into an output's port, that port shows it."),
}
# the words a delete or an add says
OUTPUT_UNWIRED = "{label} is one of the meta controller's windows: its wires are gone, it shows its ground"
ALL_UNWIRED = ("All outputs stays (every window reads it): its wires are gone, so the "
               "windows show their own wires, else their ground")
CANVAS_UNWIRED = "Canvas is the meta controller's: its wire is gone, it shows output 1 again"
# the canvas's default cable from output 1 (`graph.CANVAS_FOLLOWS`), in words
FOLLOWS_SAID = ("output 1 shows behind this page's nodes until a picture is wired into the "
                "Canvas")
FOLLOWS_STAYS = ("the Canvas shows output 1 until a picture is wired into it — to hide it, "
                 "switch it off on the Canvas node")
FOLLOWS_AGAIN = "the Canvas shows output 1 again"
FOLLOWS_ALREADY = "the Canvas already shows output 1"
# the meta controller's bus cables from All outputs into each
# window (`graph.BusCuts`) — which of them stand is the loadable patch's
# (`loadable.LoadedPatch.bus`, saved under `bus`), in words
BUS_SAID = ("the bus cable: All outputs' picture on {label} — cut it and {label} shows "
            "nothing with this patch (a patch saves its cuts)")
BUS_IDLE = "nothing is wired into All outputs"
BUS_SAME_PORT = "All outputs' picture goes into a window's (output.1.image …)"
BUS_NO_SHOW = "no patch is loaded: a patch holds which cables from All outputs stand"
BUS_NO_EFFECT = ("{wire} is a bus cable: put the node on All outputs' picture, or "
                 "wire the window a picture of its own")
# a window the loadable patch wires or cuts that this
# meta controller has not open — requested, said, never an error: the loadable patch is a
# complete look, the meta controller is what is plugged in
WINDOW_WANTED = ("this patch wires Output {n}, which is not open on this Mac — choose a "
                 "display for it on OUTPUT to show it")


def wanted_windows(spec, bus_cuts=None) -> list[int]:
    """The windows the loadable patch asks for: every `output.<n>` its section
    wires into, and every one its bus cuts (the loadable patch's `graph.BusCuts`) name, in
    order. `ui_graph.window_wants` says those nothing shows (`WINDOW_WANTED`), so the owner can
    give them a display. Pure; nothing is opened here."""
    want: set[int] = set()
    wires = list(getattr(spec, "wires", None) or ())
    cut = list(getattr(bus_cuts, "cut", None) or ())
    for w in (*wires, *cut):
        node = getattr(w, "node", "") or ""
        head, _, n = node.partition(".")
        if head == "output" and n.isdecimal():
            want.add(int(n))
    return sorted(want)


# a point cloud's device pick (its side pane and its node's menu, `set_cloud_device`)
CLOUD_DEVICE_SAID = "{cloud}: {device}"
CLOUD_NO_SUCH = "no {cloud} node in this patch"
CLOUD_CROP_SAID = "{cloud}: {n} crop quads"
# hands over: on picture cable `src → dst` a hands node in a scene of its
# own (no camera: the reference eye, so the hands keep their size and place
# on screen) laid over the picture by one composite, and its guide by a
# second, which feeds `dst`: the guide is last, so nothing the starter
# spawns bends it; both laid at `framewords.HANDS_ALPHA`
HANDS_SAID = ("hands over: {hands} in {scene}; {src} → {a} under, {scene} over; "
              "{a} → {b} under, {guide} over; {b} → {dst}")
HANDS_UNWIRED = (" — left unwired: {a}.under (wire a picture into it) and {b}'s picture")
HANDS_MANY_FEEDS = ("{src} feeds {n} picture ports: say which — starters ▸ hands over on "
                    "that cable")
# feedback is a delay loop with a blend — on picture cable `src → dst` a
# new composite spliced in by the insert table (`_onto`, the cable's
# picture into its `over`), its picture round through a new delay and a
# new fade into its `under`. The fade is the decay: a delay has no params
# of its own (DECISIONS: "decay, mix and tint are an effect's
# after it"), and `fade.glsl` multiplies the whole premultiplied picture,
# colour and alpha alike, by `FEEDBACK_LEVEL` a frame — so the trail fades
# towards clear (not to an opaque black ghost, as a palette's val slice,
# which keeps alpha, would leave over a picture under it or the desktop), a
# half-covered fringe at the same rate as the face it edges, gone in about
# ten frames, never piling up. Laid *over*, not add: the picture is never
# brighter than it was, and the trail shows where the picture is
# see-through (the scene's ground), as the look-back's tracers did —
# "laid add" on the composite's menu brightens it instead. There may be
# many: each is its own composite, delay and fade instance.
FEEDBACK_FILE = "fade"
# the tracers starters — Delay (8, 30 Hz) → Trail (add) →
# Composite (add); a migrated look-back gets the whole chain, not a starter
TRACERS_FILE = "trail"
TRACERS_DEPTH = 8
TRACERS_HZ = 30.0
TRACERS_LAY = 1                       # trail.glsl's Lay: add
FEEDBACK_LEVEL = 0.75                  # the fade's level: how much of last frame stays
FEEDBACK_SAID = ("feedback: {src} → {comp} over → {dst}; {comp} → {delay} → {fx} → {comp} "
                 "under — {fx} level {level:g} is how much of last frame stays")
FEEDBACK_LOOP_SAID = ("feedback: {comp} → {delay} → {fx} → {comp} under — {fx} level {level:g} "
                      "is how much of last frame stays")
FEEDBACK_UNWIRED = (" — left unwired: {comp}.over (wire a picture into it) and the composite's "
                    "picture")
# the picker's feedback on a scene whose picture is not one thing: refused
# (never a dead `scene → composite.<n>.over` nothing pulls)
FEEDBACK_MANY_FEEDS = ("{src} feeds {n} picture ports: say which — starters ▸ feedback on that "
                       "cable, or add feedback after on {src}")
FEEDBACK_NO_FEED = "{src} feeds no picture port: wire its picture somewhere first"
# the scene chain: a new loadable patch's whole section and the first starter —
# shape and camera → scene → All outputs, plain faces (no pattern wire). The
# camera is a node of the section like any other (`SCENE_NODES`), never implied
SCENE_NODES = ({"kind": rgraph.CAMERA_KIND},)
SCENE_CHAIN = ((SHAPE, "scene.geometry"), (f"{rgraph.CAMERA_KIND}.1", "scene.camera"),
               ("scene", f"{rgraph.ALL_OUTPUTS}.image"))
NEW_CHAIN = (SHAPE, "scene", rgraph.ALL_OUTPUTS)   # its row of nodes, left to right
NEW_CAMERA = f"{rgraph.CAMERA_KIND}.1"             # laid under the shape
STARTER_SAID = "scene chain: shape + camera → scene → All outputs"
# a starter that takes All outputs'
# picture says what fed it before — its words' tail
STARTER_REPLACED = " — in place of {was} into All outputs"
# the cut-out starter's words, and the scene it lays the
# foreground over drawing nothing until a shape is wired in
CUT_OUT_SAID = ("cut-out: {feed} → {seg}.image, {seg}.fg over the scene in {comp} "
                "→ All outputs")
CUT_OUT_NO_SHAPE = " — left unwired: scene.geometry (wire a shape in: the scene draws nothing)"
NO_STARTER = "no starter {which!r}: the starters are " + ", ".join(w for _, w in STARTERS)
NO_CABLE_STARTER = "{label} starts from no cable: pick it from the canvas's starters"
IN_ALREADY = "{label} is in the graph already"
NOTHING_TO_DELETE = "nothing to delete: {what} has no wires"
NO_SUCH_WIRE = "{wire}: no such wire"
NO_SUCH_EFFECT = "{of}: no such effect instance in the graph"
SLOTS_FULL = "{of} has {most} slots already: the most one effect has"
SLOT_ADDED = ("{label} slot {k} added: wire a picture into {name}.image, and {name} out — "
              "the same knobs")
SLOT_DROPPED = "{label} slot {k} removed"


CARD_KINDS = ("effect",)                # the kinds whose thumbnail has the chip
# how each canvas kind's thumbnail is
# found — "picture": the picture the node makes (`graph.picture`);
# "scene": a geometry, which makes draw calls, not a picture — the scene
# that draws it, faint (`THUMB_FAINT`); "window": an output — what the
# window shows (output 1 the page's `outputs.Preview`, any other its
# presenter's picture: `render.thumb_source`); "mask": a matte's or a
# segment's mask, in grey, white where it passes. A kind missing here whose
# node's output is a picture (a kind added later) is a
# "picture" too (`thumb_of`); the rest (All outputs, the camera, ground,
# the modulation side) stay text.
THUMBS: dict[str, str] = {
    "channel": PICTURE, "pattern": PICTURE, "scene": PICTURE,
    "composite": PICTURE, "switch": PICTURE, "delay": PICTURE, "resize": PICTURE,
    "effect": PICTURE,
    "guide": PICTURE,
    # a cut is its picture; a
    # matte's is its mask, and a segment's its matte (fg, bg are its pins)
    "cut": PICTURE, "matte": MASK_PIC, "segment": MASK_PIC, "handmask": MASK_PIC,
    "bodymask": MASK_PIC,
    "shape": SCENE_PIC, "cloud": SCENE_PIC, INSTANCES_KIND: SCENE_PIC, "hands": SCENE_PIC,
    "output": WINDOW_PIC,
}


def thumb_of(name: str, ref=None) -> str | None:
    """How canvas node `name`'s thumbnail is found (`THUMBS`), its render
    node `ref` deciding for a kind the table does not name; None: text."""
    kind = kind_of(name)
    if kind in THUMBS:
        return THUMBS[kind]
    if kind in (None, rgraph.ALL_OUTPUTS, rgraph.GROUND):
        return None
    return PICTURE if getattr(ref, "OUTPUT", None) == IMAGE else None


def kind_of(name: str) -> str | None:
    """A canvas name's kind: a wired frame's (`graph.
    wire_node_kind(…)`), All outputs' own key, the clouds, and
    `ground` — no render node, but drawn so its wires
    are seen; None for a name no wired frame has a node for (an old id,
    `frame`, `fx`)."""
    if not isinstance(name, str):
        return None
    if name == rgraph.ALL_OUTPUTS:
        return rgraph.ALL_OUTPUTS
    kind = rgraph.wire_node_kind(name)
    return None if kind in ("frame", "fx") else kind


def _takes(kind: str | None, name: str | None = None) -> dict[str, str]:
    """A canvas kind's input ports (`graph.WIRED_TAKES`; All outputs' are an
    output's); with `name`, an effect node's or a slot's are its file's
    (`graph.takes_of`: a knob's field port; a field port, or no picture
    port on a field generator)."""
    if kind in ("effect", "slot") and name:
        return rgraph.takes_of(name, kind)
    if kind == rgraph.ALL_OUTPUTS:
        kind = "output"
    return rgraph.WIRED_TAKES.get(kind or "", {})


def _makes(kind: str | None, name: str | None = None) -> str | None:
    """What a canvas kind puts out (`graph.WIRED_MAKES`); with `name`, a
    slot's is its file's (a field maker's field)."""
    if kind in ("effect", "slot") and name:
        return rgraph.makes_of(name, kind)
    return rgraph.WIRED_MAKES.get(kind or "")


def _slot_name(slots, n: int) -> str:
    if isinstance(slots, Mapping):
        return str(slots.get(n) or "")
    for sl in slots or ():
        if getattr(sl, "n", None) == n:
            return str(getattr(sl, "name", "") or "")
    return ""


def label_of(name: str, slots=()) -> str:
    """Node `name`'s title on the canvas (`LABELS`): `hands.2` "Hands 2",
    `channel.a` "Channel A", `hands.2.guide` "Hands guide 2", `echo.3` "Echo
    3", an effect's slot `acid.1.slot.2` "acid 1 slot 2" (slot 1 "acid 1"), an effect its id
    with the dot a space ("acid 2"), a window its config name (`slots`: the
    outputs, each with `n` and `name`, or {n: name}), else "Output N"."""
    kind = kind_of(name)
    if kind == rgraph.ALL_OUTPUTS:
        return LABELS[kind]
    if kind == "output":
        n = int(name.partition(".")[2])
        return _slot_name(slots, n) or f"{LABELS['output']} {n}"
    if kind == "effect":
        return name.replace(".", " ")
    if kind == "slot":
        # (slot 1 is the effect's own picture: it says the effect)
        effect, k = rgraph.slot_parts(name)
        words = effect.replace(".", " ")
        return words if k == 1 else f"{words} {LABELS['slot']} {k}"
    if kind == "channel":
        return f"{LABELS['channel']} {name.partition('.')[2].upper()}"
    if kind == "guide":
        n = rgraph.split_instance(rgraph.hands_of(name))[1]
        return f"{LABELS[kind]} {n}"
    if kind in LABELS:
        rest = name.partition(".")[2]
        return f"{LABELS[kind]} {rest}" if rest else LABELS[kind]
    return name


def params_of(name: str) -> str:
    """The prefix the params of node `name` of a kind not under the id rule
    are found by (`graph.param_prefix`: the canvas's `output.canvas`); an
    effect's slot's knobs are its effect's. An id-rule node's and an effect's params
    are read off their ids (`param_ids`), and its prefix is its id."""
    kind = kind_of(name)
    if kind == "slot":
        return rgraph.effect_of(name)
    if kind in (rgraph.ALL_OUTPUTS, None):
        return name
    return rgraph.param_prefix(name)


def _under(pid: str, pre: str) -> bool:
    """Is `pid` a param `<pre>.<key>` of the node whose prefix is `pre` — not of a
    later instance's (`output.canvas.x` is never output 1's): `patches._owning_row`'s
    rule, a number right after the prefix being the instance's."""
    if not pid.startswith(pre + "."):
        return False
    return not pid[len(pre) + 1:].split(".", 1)[0].isdecimal()


def param_ids(reg, nid: str) -> list[str]:
    """The registry ids under canvas node `nid`: the ids with `params_of`'s prefix, the continuous
    ones first and then the rest, each run in registry order; an alias left out.
    [] for a node with no param (a device's, a lane's). A scan of the registry, so
    asked when something moves, never per frame. The panel's selection and node
    mode's rows both read this, so a node has one list of params."""
    name = nid.partition(":")[2] if nid.startswith("render:") else nid
    # a node's own params, read off their ids (`view.node_owner`: an
    # id-rule node's, an effect's, a hands node's or a channel's
    # `<id>.<key>`, a keyed node's `<id>.key.<knob>`; an effect's slot shows
    # its effect's knobs)
    kind = kind_of(name)
    mine = rgraph.effect_of(name) if kind == "slot" else name
    own = [p.id for p in reg if not p.alias
           and (node_owner(p.id) in (name, mine) or canvas_node(node_owner(p.id)) == name)]
    ids = []
    if rgraph.node_number(name) is None and kind_of(name) not in ("effect", "slot"):
        pre = params_of(name)
        ids = [p.id for p in reg if not p.alias and (p.id == pre or _under(p.id, pre))
               and node_owner(p.id) is None]
    ids += own
    return sorted(ids, key=lambda pid: reg[pid].kind is not Kind.CONTINUOUS)




def scene_links(spec, name: str) -> tuple[list[str], list[str], list[str]]:
    """Scene `name`'s neighbours in the wired frame `spec`, as node names
    (`graphmodel.scene_links` over its wires)."""
    return graphmodel_links(spec.all_wires() if spec is not None else (), name)


def _params_said(name: str) -> str:
    """A node's params' prefix for its hover and side head, where it differs
    from its id."""
    pre = params_of(name)
    return "" if pre == name else f" · params {pre}.*"


def hover_of(name: str, slots=(), *, tip: str = "") -> str:
    """Node `name`'s hover (`HOVERS`): what it is in one line (an
    effect's own `@tip`, when its file has one), then its id and its params'
    prefix (`_params_said`) — "… · id canvas · params output.canvas.*", so
    `output.canvas.x` under a node called Canvas reads why."""
    kind = kind_of(name)
    text = tip if kind == "effect" and tip else HOVERS.get(kind or "", "")
    out = f"{text} · id {name}" if text else f"id {name}"
    return out + _params_said(name)


def side_head(n: VNode) -> str:
    """A frame node's side-panel header: its title, its id where that says
    more than the title does, and, where it differs, its params' prefix —
    "Canvas · params output.canvas.*", and plain "Shape" for `shape`."""
    name = n.id.partition(":")[2]
    said = "" if name.lower() == n.label.lower() else f" · {name}"
    return n.label + said + _params_said(name)


def _tip(reg, name: str) -> str:
    """Effect instance `name`'s file's `@tip`, its first sentence (a hover is
    one line); "" with no FxState to ask."""
    specs = getattr(getattr(reg, "fx_state", None), "specs", None) or {}
    spec = specs.get(name) or specs.get(rgraph.split_instance(name)[0])
    tip = str(getattr(spec, "tip", "") or "")
    head, dot, _ = tip.partition(". ")
    return (head + "." if dot else tip).strip()


def aux_shown(reg, effect: str, wired: bool = False) -> bool:
    """Does effect instance `effect`'s node draw an `aux` port? When
    its file reads one (`fx.EffectSpec.aux`: Blend, Displace on this
    build), or a saved wire goes into it (kept and drawn, so it can be seen
    and deleted); also with no FxState to ask (a stand-in registry)."""
    if wired:
        return True
    st = getattr(reg, "fx_state", None)
    files = getattr(st, "files", None) or getattr(st, "specs", None)
    if not files:
        return True
    spec = files.get(rgraph.split_instance(effect)[0]) or files.get(effect)
    return spec is None or bool(getattr(spec, "aux", True))


def canvas_node(name: Any) -> Any:
    """The canvas node a wire's end is drawn on: a pin's node (`scene.depth`
    → `scene`), an effect's slot's effect (`acid.1.slot.2` →
    `acid.1`: one node, one set of knobs), else the name itself."""
    return rgraph.pin_node(name) or rgraph.effect_of(name)


def slot_names(spec, effect: str) -> list[str]:
    """Effect instance `effect`'s slots that section `spec` declares, in
    order (slot 1 alone for an effect only a wire names): the rows of
    ports its node draws."""
    at = next((e for e in (getattr(spec, "effects", None) or ()) if e.name == effect), None)
    return ([x.name for x in at.slot_list()] if at is not None
            else [rgraph.slot_name(effect, 1)])


def mover_targets(spec, kinds: tuple[str, ...] = POSE_KINDS) -> list[str]:
    """The nodes of section `spec` of `kinds` a mover may target, in section
    order: `POSE_KINDS` (each shape and point cloud) for a mover that writes
    pose params, `GRIP_KINDS` (the hands too) for the grip."""
    return [n for n in frame_names(spec) if kind_of(n) in kinds] if spec else []


def holds(spec, table, nid: str, outputs: Iterable[str] | None = None) -> bool:
    """Does the loadable patch as it stands hold canvas node `nid`: a frame
    node (`render:…`) its graph `spec` names, or one the canvas draws
    whatever it names (All outputs, the Canvas, ground, a channel, an output
    window: one of `outputs`, the windows there are; None: not known, so any
    `output.N`); a modifier (`mod.N`) its `table` holds (None: not known, so
    held); any other node — a device's, a lane's, a group's, a macro's — is
    not the loadable patch's and is held."""
    if nid.startswith("render:"):
        name = nid.partition(":")[2]
        if name in (rgraph.ALL_OUTPUTS, rgraph.CANVAS, rgraph.GROUND) or name in frame_names(spec):
            return True
        if kind_of(name) == "output":
            n = name.partition(".")[2]
            return name in outputs if outputs is not None else n.isdigit() and int(n) >= 1
        letters = spec.channel_letters() if spec is not None else ()
        return name in {rgraph.channel_name(c) for c in letters}
    if nid.startswith("mod."):
        return table is None or table.modifier(nid) is not None
    return True


def frame_names(spec) -> list[str]:
    """Every node wired frame `spec` names, once, in section order: its
    entries' (the hands, the effects, then the rest as read), then each
    wire's ends (`ground` too: drawn so its wires are seen) — with the hands node each
    guide is of just before it. A pin (`scene.cover`) is its node's; an
    effect's slot its effect's."""
    if spec is None:
        return []
    raw: list[str] = [rgraph.wired_hands_name(h.n) for h in spec.hands]
    raw += [e.name for e in spec.effects]
    for _, got in spec.others:
        name = getattr(got, "name", None)
        if isinstance(name, str):
            raw.append(name)
    for w in spec.all_wires():
        raw += [w.src, w.node]
    out: list[str] = []
    for name in dict.fromkeys(canvas_node(x) for x in raw):
        kind = kind_of(name)
        if kind is None:
            continue
        if kind == "guide" and rgraph.hands_of(name) not in out:
            out.append(rgraph.hands_of(name))
        if name not in out:
            out.append(name)
    return out


def unreached(spec) -> frozenset[str]:
    """The nodes of section `spec` that reach no sink (`graph.reaches`):
    drawn faint, never run — every kind of node declared or wired with no
    path to an output's port or All outputs' (a hands node by its wire
    into a scene's `geometry` or a guide's `hands`, not by name; the windows and All
    outputs are the sinks, never faint)."""
    if spec is None:
        return frozenset()
    got = set(rgraph.reaches(spec))
    # (an effect or its slot no wire feeds reads nothing — never
    # built, faint, its outs kept; an effect's node is drawn
    # reached while any of its slots is)
    # (a file that takes no picture — a field generator,
    # Point, Rings … — is fed by nothing by design, and reaches what it feeds)
    got -= rgraph.unfed(spec)
    got |= {rgraph.effect_of(n) for n in got if kind_of(n) == "slot"}
    return frozenset(n for n in frame_names(spec) if n not in got
                     and kind_of(n) not in ("output", rgraph.ALL_OUTPUTS, rgraph.GROUND,
                                            rgraph.CANVAS))


class GroundNode(rgraph.Node):
    """`ground` on the canvas: the source a wire into an output's port
    names to show the window's background there. No render node is ever
    built for it (the output clears to its ground); this stands in so the
    wire is drawn, and can be deleted, like any other."""

    KIND = "ground"
    OUTPUT = IMAGE


class CameraNode(rgraph.Node):
    """A camera (`camera.<n>`) on the canvas: a world object whose state the
    scene it is wired into reads (`graph.Frame.camera_of`). No render node
    is ever built for it; this stands in so it and its wire are drawn,
    selected and deleted like any other."""

    KIND = CAMERA_KIND
    OUTPUT = rgraph.CAMERA


# a frame kind → the render class its node is (a built one is taken only
# when it is of this class; each such stands in)
FRAME_CLASS: dict[str, type] = {
    "scene": rgraph.Scene, "shape": rgraph.Shape, "hands": rgraph.Hands,
    "guide": rgraph.HandsGuide, "cloud": rgraph.PointCloud,
    "pattern": rgraph.PatternNode, "channel": rgraph.MediaNode, "effect": rgraph.Effect,
    "composite": rgraph.Composite, "switch": rgraph.SwitchNode,
    "delay": rgraph.Delay, "resize": rgraph.ResizeNode,
    "matte": rgraph.MatteNode, "cut": rgraph.CutNode, "segment": rgraph.SegmentNode,
    "handmask": rgraph.HandMaskNode,
    "bodymask": rgraph.BodyMaskNode, CAMERA_KIND: CameraNode,
    INSTANCES_KIND: rgraph.Instances,
    "output": rgraph.Output, rgraph.ALL_OUTPUTS: rgraph.Output,
    rgraph.GROUND: GroundNode, rgraph.CANVAS: rgraph.Canvas,
}


def _stand_in(name: str, spec=None) -> rgraph.Node | None:
    """A render node of kind `name`'s for the canvas to draw where the
    renderer built none (unreached, or not reached this frame): never built
    into a graph, never run. Every kind of a wired frame has one (an
    effect's slot is no node: its effect's); a composite's blend is the
    section's (`spec`)."""
    kind = kind_of(name)
    if kind is None:
        return None
    rest = name.partition(".")[2]
    if kind == "effect":
        return rgraph.Effect(name, node=name)
    if kind == "composite":
        c = next((c for c in (spec.composites() if spec is not None else ()) if c.name == name),
                 None)
        return rgraph.Composite(name, blend=c.blend if c is not None else "over")
    if kind == "channel":
        return rgraph.MediaNode(name, rest)
    if kind == "cloud":
        c = next((c for c in (getattr(spec, "clouds", None) or ()) if c.name == name), None)
        return rgraph.PointCloud(name, c.device if c is not None else "")
    if kind in ("output", rgraph.ALL_OUTPUTS):
        return rgraph.Output(name, int(rest) - 1 if rest.isdecimal() else -1)
    if kind == "slot":
        return None
    r = FRAME_CLASS[kind](name)
    if kind in STAND_IN_SAID:                        # its body line, in words
        into = {w.port: w.src for w in (spec.all_wires() if spec is not None else ())
                if w.node == name}
        r.said = r.refused = STAND_IN_SAID[kind](name, into)
    return r


def _matte_said(name: str, into: dict[str, str]) -> str:
    src = into.get("image")
    return f"a mask of {src}'s picture" if src else MATTE_UNWIRED


def _cut_said(name: str, into: dict[str, str]) -> str:
    if "image" not in into:
        return CUT_NO_PICTURE
    m = into.get("mask")
    return f"{into['image']} cut by {m}" if m else CUT_NO_MASK


def _bodymask_said(name: str, into: dict[str, str]) -> str:
    src = into.get("cloud")
    return f"the polygon the body in {src} makes" if src else rgraph.BODYMASK_UNWIRED


def _instances_said(name: str, into: dict[str, str]) -> str:
    src = into.get("geometry")
    return f"copies of {src}" if src else rgraph.INSTANCES_UNFED.format(name=name)


def _handmask_said(name: str, into: dict[str, str]) -> str:
    src = into.get("hands")
    return f"the polygon {src}'s fingertips make" if src else rgraph.HANDMASK_UNWIRED


def _segment_said(name: str, into: dict[str, str]) -> str:
    src = into.get("image")
    return f"{src} into it: no worker runs until it is reached" if src else SEGMENT_UNWIRED


# what a matte, a cut or a segment the renderer built
# none of says (`summary` reads `said`): unwired, or wired but reached by
# nothing — a built one says its own (`graph.MatteNode.run` …)
MATTE_UNWIRED = "nothing wired into its image: no mask"
CUT_NO_PICTURE = "nothing wired into its image: no picture"
CUT_NO_MASK = "no mask wired: its picture through, whole"
SEGMENT_UNWIRED = "nothing wired into its image: no worker runs"
STAND_IN_SAID: dict[str, Callable[[str, dict[str, str]], str]] = {
    "matte": _matte_said, "cut": _cut_said, "segment": _segment_said,
    "handmask": _handmask_said, "bodymask": _bodymask_said, INSTANCES_KIND: _instances_said}


def _built(rnodes: Iterable[rgraph.Node]) -> dict[str, rgraph.Node]:
    """The render nodes the renderer built, by the canvas name each stands
    for: an effect by its instance, a channel by `channel.<c>` (its first
    node: a composite's own fit and a wire's are one channel), the rest by
    name — each only when it is of its kind's class (`FRAME_CLASS`)."""
    out: dict[str, rgraph.Node] = {}
    for r in rnodes:
        if isinstance(r, rgraph.Effect):         # (a slot is drawn on its effect's node)
            name = r.effect
        elif isinstance(r, rgraph.MediaNode):
            name = rgraph.channel_name(r.channel)
        else:
            name = r.name
        cls = FRAME_CLASS.get(kind_of(name) or "")
        if cls is None or not isinstance(r, cls) or name in out:
            continue
        out[name] = r
    return out


def frame_of(spec, render_graph=None):
    """The wired frame the canvas draws: the loadable patch's section
    (every load's); with none, the frame the renderer drew (its wiring),
    else `{"frame": "wired"}`'s nothing."""
    if spec is not None:
        return spec
    wired = getattr(render_graph, "wiring", None)
    if wired is not None:
        most: dict[str, int] = {}
        for x in wired.slots:                     # each effect's slots
            most[x.effect] = max(most.get(x.effect, 1), x.k)
        effects = tuple(rgraph.EffectAt(*rgraph.split_instance(e), slots=k)
                        for e, k in sorted(most.items()))
        return rgraph.GraphSpec(
            hands=tuple(wired.nodes()),
            effects=effects, others=tuple(("composite", c) for c in wired.composites),
            wires=tuple(wired.wires))
    return rgraph.read_graph({rgraph.FRAME_KEY: rgraph.WIRED_FRAME})


# a node's fields `build` sets before its post pass, but its ports and `ref` (compared by identity)
_SHELL = tuple(f.name for f in fields(VNode) if f.name not in ("ports", "ref"))
# a node's fields a client's copy is made of, but its ports, `ref` and its reading (`up`)
_COPIED = tuple(k for k in _SHELL if k != "up")


def _state(r: Any) -> dict[str, Any]:
    """A stand-in's own state, but its inputs."""
    return {k: v for k, v in vars(r).items() if k != "inputs"}


def _shell(n: VNode, names: tuple[str, ...] = _SHELL) -> tuple:
    d = n.__dict__
    return tuple(d[k] for k in names)


class _PortSpec:
    """A port as `build` makes it, before the view holds it: what a `VPort`
    is made of (its arguments, but its readings), each node's in the order
    its ports are drawn; `port(hit)` the `VPort`, `patched` where a cable of
    the view (its pins `hit`) ends on one of its pins."""

    __slots__ = ("addr", "bipolar", "direction", "group", "id", "layer", "name", "param", "pins",
                 "type")

    def __init__(self, id: str, name: str, direction: str, type: str = VALUE, group: str = "", *,
                 pins: tuple[str, ...] = (), param: str | None = None, addr: str | None = None,
                 bipolar: bool = False, layer: str = "") -> None:
        self.id, self.name, self.direction, self.type, self.group = id, name, direction, type, group
        self.pins = pins or (id,)
        self.param, self.addr, self.bipolar, self.layer = param, addr, bipolar, layer

    def key(self, hit: Container[str]) -> tuple:
        """What `port(hit)` is made of, compared between two builds."""
        return (self.id, self.name, self.direction, self.type, self.group, self.pins, self.param,
                self.addr, self.bipolar, self.layer, any(pin in hit for pin in self.pins))

    def port(self, hit: Container[str]) -> VPort:
        return VPort(self.id, self.name, self.direction, self.type, self.group,
                     patched=any(pin in hit for pin in self.pins), pins=self.pins,
                     param=self.param, addr=self.addr, bipolar=self.bipolar, layer=self.layer)


class Reuse:
    """What one client's builds keep for the next (`build`'s `reuse`): each
    param's render node (`owner_id`: whether this graph has it is asked of
    the build's nodes) and its port's group (`_sub_group`), by its id and
    group, both read off the id; good while the registry's params hold (its
    add / remove serial: whether an id is an effect's is read off the effect
    files) and the functions that read them are the same (a reload makes new
    ones), let go when either moves. And whether a layered row is shadowed by
    an invariant control (`shadowing`)."""

    def __init__(self) -> None:
        self.key: tuple | None = None
        self.owner: dict[tuple[str, str], str | None] = {}
        self.group: dict[tuple[str, str], str] = {}
        self.shadow_key: tuple | None = None
        self.shadow: dict[str, bool] = {}
        # each node of the last build by id: (its fields and its ports' specs, the node)
        self.nodes: dict[str, tuple[tuple, VNode]] = {}
        # the client's copies of the last `values`: a node's by its node's id, a cable's by its id
        self.copies: dict[str, tuple[tuple, VNode]] = {}
        self.cable_copies: dict[str, tuple[tuple, VCable]] = {}
        # the render nodes the last build stood in for the renderer's, by name (`_stand_in`)
        self.stand_ins: dict[str, rgraph.Node] = {}

    def stand_in(self, name: str, fresh: rgraph.Node, kept: dict[str, rgraph.Node]) -> rgraph.Node:
        """The stand-in for render node `name`: the last build's while it is
        `fresh`'s kind and holds what `fresh` does but its inputs (which the
        build sets: `fresh`'s are taken), else `fresh`; told to `kept`."""
        old = self.stand_ins.get(name)
        if old is not None and type(old) is type(fresh) and _state(old) == _state(fresh):
            old.inputs = fresh.inputs
            fresh = old
        kept[name] = fresh
        return fresh

    def shadowing(self, key: tuple) -> dict[str, bool]:
        """Whether a layered row's control is invariant (`Bindings.is_invariant`),
        by its source: good while the invariant rows' sources, the MIDI roles,
        the desk's profile and `is_invariant` itself hold (`key`)."""
        if key != self.shadow_key:
            self.shadow_key, self.shadow = key, {}
        return self.shadow

    def holding(self, key: tuple) -> Reuse:
        if key != self.key:
            self.key, self.owner, self.group = key, {}, {}
            self.copies, self.cable_copies = {}, {}     # a copy's words read the effect files
        return self


def build(table: Bindings, reg: Registry, router: Router | None = None, devices=None,
          render_graph: rgraph.Graph | None = None, spec=None, *, slots=(), bus_cuts=None,
          groups=None, open_clusters: Iterable[str] = (), meta_groups=None,
          reuse: Reuse | None = None) -> View:
    """The view of `table`, `reg`, `router`, the device registry `devices`
    and the render graph `render_graph` (the renderer's last), with the
    loadable patch's graph `spec` kept on the view. `slots` the meta
    controller's outputs (each with `n` and `name`: a window's title is its
    config name); `bus_cuts` the meta controller's own wires
    (`graph.BusCuts`: the bus cables drawn), else the render graph's — what
    it was built with; `groups` the loadable patch's groups
    (`loadable.GROUPS_KEY` entries: `View.groups`); `open_clusters` the
    interface nodes (``device:<role>``) whose analyzers are drawn
    (`attach_clusters`); `meta_groups` the meta controller's groups (patch →
    ``{"members", "name"}``), a node each (`META_GROUP`), whatever patch is loaded.
    `reuse`: what the client's last build kept (`Reuse`); the view is the
    same with it or without."""
    view = View(spec=spec)
    kept = (reuse if reuse is not None else Reuse()).holding(
        (getattr(reg, "serial", len(reg)), owner_id, _sub_group))
    if bus_cuts is None:
        bus_cuts = getattr(render_graph, "bus_cuts", None)
    nodes: dict[str, VNode] = {}
    src_pins: dict[tuple | str, str] = {}       # lane key → pin
    lanes: dict[str, tuple | str] = {}          # address → its lane key, once a build

    def lane_key(addr: str) -> tuple | str:
        got = lanes.get(addr)
        if got is None:
            got = lanes[addr] = _lane_key(router, addr)
        return got
    pin_type: dict[str, str] = {}

    def add_node(n: VNode) -> VNode:
        nodes[n.id] = n
        return n

    def spec_of(nid: str, pid: str) -> _PortSpec | None:
        """Node `nid`'s first port `pid`, as `VNode.port` finds it."""
        return next((q for q in specs.get(nid, ()) if q.id == pid), None)

    specs: dict[str, list[_PortSpec]] = {}      # each node's ports, made VPorts once all are in

    def add_port(n: VNode, port: _PortSpec) -> _PortSpec:
        specs.setdefault(n.id, []).append(port)
        for pin in port.pins:
            view.pins[pin] = (n.id, port.id)
            pin_type[pin] = port.type
        return port

    def add_source(n: VNode, addr: str, name: str, kind: str = VALUE,
                   group: str = "", bipolar: bool = False) -> str:
        key = lane_key(addr)
        if key in src_pins:
            return src_pins[key]
        pin = f"out:{addr}"
        add_port(n, _PortSpec(pin, name, OUT, _port_type(kind), group, addr=addr,
                          bipolar=bipolar))
        src_pins[key] = pin
        return pin

    # ---- the sources: devices, the analyzer, LFOs, modifiers ----
    by_scheme, midi_first = _device_schemes(devices)
    # a layered device's nodes by role and layer, and each
    # port's pin on them by (node id, address): the first layer's pins are
    # ``out:<address>`` (so a drag or a Learn reads them as before), every
    # other node's carry its tag (``out:<address>|global``)
    layered: dict[str, dict[str, VNode]] = {}
    lpins: dict[tuple[str, str], str] = {}

    def add_layer_port(n: VNode, addr: str, name: str, kind: str, group: str,
                       layer: str, bipolar: bool = False) -> str:
        k = (n.id, addr)
        if k in lpins:
            return lpins[k]
        first = n.kind == "device" and n.id == f"device:{n.role}"
        if first:
            pin = add_source(n, addr, name, kind, group, bipolar)
            port = spec_of(n.id, pin)
            if port is not None:
                port.layer = layer
        else:
            pin = f"out:{addr}|{n.layer}"
            add_port(n, _PortSpec(pin, name, OUT, _port_type(kind), group, addr=addr,
                              bipolar=bipolar, layer=layer))
        lpins[k] = pin
        return pin

    listed = list(devices or ())
    kinects = [d for d in listed if getattr(d, "kind", "") in SENSOR_TITLES]
    for d in listed:
        for node, ports in device_nodes(d, table):
            kind = getattr(d, "kind", "")
            if kind in SENSOR_TITLES:                   # the sensor, not the role it is listed under
                node.label = kinect_label(d, sum(getattr(k, "kind", "") == kind for k in kinects))
            n = add_node(node)
            if node.layer:
                layered.setdefault(node.role, {})[node.layer] = n
            for p, group, layer in ports:
                bip = bool(getattr(p, "bipolar", False))
                if node.layer:
                    add_layer_port(n, p.address, p.label, p.kind, group, layer, bip)
                else:
                    add_source(n, p.address, p.label, p.kind, group, bip)

    labels = getattr(router, "labels", {}) if router is not None else {}

    # a node per bank voice (the LFOs, the envelopes), by id —
    # ids keep their gaps — then the sequencer's one node, a trigger out
    # per lane
    for scheme in BANK_SCHEMES:
        names = list(labels.get(scheme) or [])
        word = "LFO" if scheme == "lfo" else scheme
        for k in bank_ids(router, reg, scheme):
            i = k - 1
            n = add_node(VNode(f"{scheme}.{k}", scheme, names[i] if i < len(names)
                               and names[i] else f"{word} {k}"))
            addr = router.address(scheme, i) if router is not None else f"{scheme}:{i}"
            add_source(n, addr, "out")
    if has_sequencer(router, reg):
        n = add_node(VNode(SEQ, SEQ, "sequencer"))
        for li in range(seqmod.LANES):
            addr = router.address(SEQ, li) if router is not None else f"{SEQ}:{li}"
            add_source(n, addr, f"lane {li + 1}", TRIGGER, group="lanes")

    for m in _modifiers(table):
        n = add_node(VNode(m.id, "modifier", f"{m.id} {m.kind}", ref=m))
        for k in range(modmod.INPUTS.get(m.kind, len(m.inputs))):
            add_port(n, _PortSpec(f"in:{m.id}.{k}", f"in {k + 1}" if modmod.INPUTS.get(
                m.kind, 1) > 1 else "in", IN))
        add_source(n, m.address, "out", m.out)

    def source_pin(addr: str) -> str:
        """The pin a row's source address leaves from: a published port's,
        else a port added for it on the node its scheme belongs to (a lost
        device publishes no ports; the keys are no device)."""
        key = lane_key(addr)
        if key in src_pins:
            return src_pins[key]
        scheme = addr.partition(":")[0]
        base, at, role = scheme.partition("@")
        owner = None
        if base in BANK_SCHEMES:
            scheme_i = router.lane(addr)[1] if router is not None else -1
            owner = nodes.get(f"{base}.{scheme_i + 1}") if scheme_i >= 0 else None
        elif base == SEQ:
            owner = nodes.get(SEQ)
        elif base == modmod.SCHEME:
            owner = nodes.get(modmod.id_of(addr) or "")
        if owner is None and at and role:
            # whoever publishes the address (a player's name, which a
            # role may be spelled as), else the role it names
            d = by_scheme.get(scheme)
            owner = nodes.get(f"device:{d.role if d is not None else role}")
        if owner is None:
            # (a row that names a role or player no device is: its placeholder, below)
            d = by_scheme.get(scheme) or (None if at and role else by_scheme.get(base))
            if d is None and base in ("cc", "note", "pitch") and midi_first and not at:
                owner = nodes.get(f"device:{midi_first}")
            elif d is not None:
                owner = nodes.get(f"device:{d.role}")
        if owner is None and base not in NO_DEVICE:
            # roles not serials: a role the registry
            # has no device for is a grey placeholder named by its role — the
            # row's qualifier, else the desk's first role, else the kind's
            # usual role — its cables dormant until a device of that role
            # comes (the same id, so it takes the placeholder's place)
            who = role if at and role else (
                (getattr(table, "primary_role", lambda: "")() or SCHEME_ROLE[base])
                if base in ("cc", "note", "pitch") else SCHEME_ROLE.get(base, base))
            nid = f"device:{who}"
            owner = nodes.get(nid) or add_node(VNode(nid, "device", who, grey=True,
                                                     status=PLACEHOLDER_STATUS, role=who,
                                                     placeholder=True))
        if owner is None:
            nid = f"source:{scheme}"
            owner = nodes.get(nid) or add_node(VNode(nid, "source", scheme, grey=True,
                                                     status="no device publishes it"))
        return add_source(owner, addr, addr.partition(":")[2] or addr)

    def row_pin(b: Binding, shadowed: bool = False) -> tuple[str, str]:
        """(the pin a desk row's cable leaves from, the subgraph it is
        inside — always none): the node of the layer it
        belongs to on a layered desk — an invariant row (layer None) the
        first node's — else `source_pin`. A
        layered row `shadowed` by an invariant control (it never acts)
        leaves that control's port on the first node, so an invariant
        control is a port there only."""
        if not b.is_midi:
            return source_pin(b.source), ""
        role_of = getattr(table, "role_of", None)
        role = (role_of(b) if role_of is not None else "") or midi_first or ""
        mine = layered.get(role)
        if mine is None:
            return source_pin(b.source), ""
        else:
            layer = PATCH_DESK_LAYER if shadowed else (b.layer or PATCH_DESK_LAYER)
            n = mine.get(layer) or mine[PATCH_DESK_LAYER]
            inside = ""
        pin = lpins.get((n.id, b.source))
        if pin is None:
            kind = TRIGGER if b.kind == "note" else VALUE
            pin = add_layer_port(n, b.source, b.bare, kind, INVARIANT if shadowed else "",
                                 "" if b.layer is None or shadowed else b.layer)
        return pin, inside

    # ---- the wired frame's nodes: the section's, in the owner's ids ----
    ctx = _Ctx()
    rnodes = list(render_graph.order) if render_graph is not None else []
    frame = frame_of(spec, render_graph)
    built = _built(rnodes)
    # the canvas's names: the patch's channels (its section's, else the
    # deck's held ones), the section's names (its clouds among them), All
    # outputs, every window the renderer drew (and any a wire names) and the
    # Canvas node
    media = getattr(reg, "media", None)
    letters = (spec.channel_letters() if spec is not None
               else tuple(getattr(media, "channels", None) or ()))
    names: list[str] = [rgraph.channel_name(c) for c in letters]
    names += frame_names(frame)
    outs = {r.name for r in rnodes if isinstance(r, rgraph.Output)}
    outs |= {n for n in names if kind_of(n) == "output"}
    names = [n for n in dict.fromkeys(names)
             if kind_of(n) not in ("output", rgraph.ALL_OUTPUTS, rgraph.CANVAS)]
    names += [rgraph.ALL_OUTPUTS, *sorted(outs, key=lambda n: int(n.partition(".")[2])),
              rgraph.CANVAS]
    if rgraph.GROUND not in names:          # on no wire: idle, the picker brings it on
        names.append(rgraph.GROUND)
    gone = unreached(frame)
    # among those wired onward, the ones that need an input (`graph.runs_unfed`
    # the generators that do not); one wired to nothing still reaches nothing
    hungry = rgraph.hungry(frame)
    refs: dict[str, rgraph.Node] = {}
    stood: set[str] = set()
    stand_ins: dict[str, rgraph.Node] = {}
    for name in names:
        r = built.get(name)
        if r is None:
            r = _stand_in(name, frame)
            if r is None:
                continue
            r = kept.stand_in(name, r, stand_ins)
            stood.add(name)
        refs[name] = r
    kept.stand_ins = stand_ins
    # a stand-in's inputs are the section's wires into it
    for w in frame.all_wires():
        r, src = refs.get(w.node), refs.get(w.src)
        if w.node in stood and src is not None and w.port in r.INPUTS:
            r.inputs[w.port] = src
    aux_wired = {w.dst for w in frame.all_wires() if w.port == rgraph.AUX}
    wired_to = {w.dst for w in frame.all_wires()}
    for name, r in refs.items():
        kind = kind_of(name)
        vkind = ("channel" if kind == "channel" else
                 "output" if kind in ("output", rgraph.ALL_OUTPUTS, rgraph.CANVAS)
                 else "render")
        n = add_node(VNode(f"render:{name}", vkind, label_of(name, slots), ref=r,
                           thumb=thumb_of(name, r),
                           status=hover_of(name, slots,
                                           tip=_tip(reg, name) if kind == "effect" else "")))
        # an effect draws one row of ports per slot — `acid.1.slot.1`'s
        # (`image`, `aux` in, its picture out), then `acid.1.slot.2`'s
        # (`image 2`, `aux 2`, `2`) — on its one node, and its knobs' field
        # ports once wired (`knob_pin`); a slot's ports are its file's (a
        # field port, a field out)
        if kind == "effect":
            for port, typ in _takes(kind, name).items():
                if f"{name}.{port}" in wired_to:
                    add_port(n, _PortSpec(f"rin:{name}/{port}", port, IN, typ))
        for slot in slot_names(frame, name) if kind == "effect" else [name]:
            k = rgraph.slot_parts(slot)[1] if kind == "effect" else 1
            tail = f" {k}" if k > 1 else ""
            skind = "slot" if kind == "effect" else kind
            for port, typ in _takes(skind, slot).items():
                if port == rgraph.AUX and kind == "effect" and not aux_shown(
                        reg, name, f"{slot}.{port}" in aux_wired):
                    continue                    # a file that reads no aux has no port
                add_port(n, _PortSpec(f"rin:{slot}/{port}", port + tail, IN, typ))
            made = _makes(skind, slot)
            if made is not None:
                add_port(n, _PortSpec(f"rout:{slot}", made + tail, OUT, made))
        if kind == rgraph.ALL_OUTPUTS:           # the bus's pins, one a port
            for port in rgraph.BUS_PORTS:
                add_port(n, _PortSpec(f"rout:{name}.{port}", port, OUT, IMAGE))
        if name == rgraph.CANVAS_FOLLOWS.src:    # output 1's picture, on to the canvas
            add_port(n, _PortSpec(f"rout:{name}", "to canvas", OUT, IMAGE))
        if kind == "segment":                    # every instance's three pins
            for p, typ in rgraph.SEGMENT_PINS.items():
                add_port(n, _PortSpec(f"rout:{name}.{p}", p, OUT, typ))
        if kind == "scene":                      # every scene's own cover, depth and relief
            for p in ("cover", "depth", "relief"):
                typ = rgraph.WIRED_MAKES[rgraph.DEPTH_PORT if p == "depth" else p]
                add_port(n, _PortSpec(f"rout:{name}.{p}", p, OUT, typ))
        if isinstance(r, rgraph.PointCloud):
            # what its device is doing, in words (none picked, not
            # listed here, waiting) — its body's first line
            n.said = rgraph.cloud_said(r.role, devices)
    ctx.names = set(refs)

    # ---- the params: every one a cable can reach ----
    rows = list(table.bindings)
    routes = [b for b in rows if b.op in MOD_OPS]
    setters = [b for b in rows if b.op not in MOD_OPS and not b.is_sink]
    macros = dict(getattr(table, "macros", {}) or {})
    targets: list[str] = []
    seen_t: set[str] = set()

    def want(pid: str | None) -> None:
        if pid and pid not in seen_t:
            seen_t.add(pid)
            targets.append(pid)

    canvas = params_of(rgraph.CANVAS)
    for p in reg:
        if p.modulatable and not p.alias:       # (no meta param is)
            want(p.id)
        elif _under(p.id, canvas):
            want(p.id)      # the Canvas node's own: its rows are its side pane's controls
    # what the loadable patch's node mode derives, drawn whether or not it acts here
    node_desk = getattr(table, "node_desk", None)
    held = node_desk.held() if node_desk is not None else ()
    for b in (*routes, *setters, *(r for h in held for r in h.rows)):
        want(b.target)
    for mid, m in macros.items():
        if m.subs or m.label:
            want(mid)
        for s in m.subs:
            want(s.base if s.depth is None else s.depth[1])
    depth_of = {b.target for b in routes}
    depth_of |= {s.depth[1] for m in macros.values() for s in m.subs if s.depth is not None}

    def param_port(pid: str, p: Param) -> _PortSpec:
        typ = TRIGGER if p.kind is Kind.TRIGGER else VALUE
        pins = (f"{BASE}:{pid}", f"{MOD}:{pid}", f"{DEPTH}:{pid}") if pid in depth_of else (
            f"{BASE}:{pid}", f"{MOD}:{pid}")
        at = (pid, p.group)
        group = kept.group.get(at)
        if group is None:
            group = kept.group[at] = _sub_group(pid, p)
        return _PortSpec(f"param:{pid}", p.label or pid, IN, typ, group=group, pins=pins, param=pid)

    for pid in targets:
        p = reg.get(pid)
        if p is None:
            nid = f"group:{MISSING}"
            owner = nodes.get(nid) or add_node(VNode(nid, "group", "missing params", grey=True,
                                                     status="ids no param has"))
            add_port(owner, _PortSpec(f"param:{pid}", pid, IN, VALUE, pins=(
                f"{BASE}:{pid}", f"{MOD}:{pid}", *((f"{DEPTH}:{pid}",) if pid in depth_of else ())),
                param=pid))
            continue
        elif (p.group in BANK_SCHEMES and pid.startswith(f"{p.group}.")
              and pid.split(".")[1].isdigit()):
            owner = (nodes.get(f"{p.group}.{pid.split('.')[1]}")
                     or _group_node(nodes, p.group, add_node))
        elif p.group == seqmod.GROUP and SEQ in nodes:
            owner = nodes[SEQ]
        elif p.group == modmod.GROUP:
            mid = ".".join(pid.split(".")[:2])
            owner = nodes.get(mid) or _group_node(nodes, p.group, add_node)
        elif is_macro(pid):
            owner = nodes.get(pid)
            if owner is None:
                m = macros.get(pid)
                owner = add_node(VNode(pid, "macro", (m.label if m and m.label else pid),
                                       ref=m))
                add_port(owner, _PortSpec(f"bus:{pid}", "out", OUT, VALUE, param=pid))
        else:
            at = (pid, p.group)
            if at in kept.owner:
                rid = kept.owner[at]
            else:
                rid = kept.owner[at] = owner_id(p, ctx)
            owner = nodes.get(rid) if rid is not None else None
            if owner is None:
                owner = _group_node(nodes, ON_GROUP.get(pid, p.group or "misc"), add_node)
        add_port(owner, param_port(pid, p))
    # a macro's knob port sits above its bus output
    for n in nodes.values():
        if n.kind == "macro":
            specs.get(n.id, []).sort(key=lambda q: q.direction == OUT)
    # the faces pattern's params in one run: the selector, the mix and the
    # eight inputs (`_sub_group`'s "pattern"), then its media
    for pat in nodes.values():
        if pat.kind == "render" and kind_of(pat.id.partition(":")[2]) == PATTERN_KIND:
            specs.get(pat.id, []).sort(key=lambda q: (q.param is not None,
                                          q.param is not None and q.group == "media"))

    # ---- the cables ----
    cut = set(getattr(router, "modgraph_cut", ()) or ()) if router is not None else set()
    ids: dict[str, int] = {}

    def cable_id(base: str) -> str:
        k = ids.get(base, 0)
        ids[base] = k + 1
        return base if k == 0 else f"{base}#{k + 1}"

    route_rest = routes_held(table, reg, router)
    for b in routes:
        src = source_pin(b.source)
        dst = f"{MOD}:{b.target}"
        p = reg.get(b.target)
        off = (not b.enabled or p is None or not p.modulatable
               or (b.source, b.target) in cut or id(b) in route_rest)
        depth, said = route_said(b, table, reg, (b.source, b.target) in cut,
                                 route_rest.get(id(b), ""))
        view.cables.append(VCable(cable_id(f"route:{b.source}>{b.target}"), src, dst,
                                  pin_type.get(src, VALUE), ref=b, kind="route", off=off,
                                  depth=depth, label=said, addr=b.source,
                                  held=route_rest.get(id(b), "")))
    inv_rows = table.invariant_rows() if hasattr(table, "invariant_rows") else []
    shadows = kept.shadowing((tuple(x.source for x in inv_rows),
                              tuple(getattr(table, "midi_roles", ()) or ()),
                              getattr(table, "profile", None),
                              getattr(type(table), "is_invariant", None)))
    for b in setters:
        # a layered row on an invariant control never acts
        shadowed = False
        if b.is_midi and b.layer is not None and hasattr(table, "is_invariant"):
            shadowed = shadows.get(b.source)
            if shadowed is None:
                shadowed = shadows[b.source] = table.is_invariant(b, inv_rows)
        src, inside = row_pin(b, shadowed)
        dst = f"{BASE}:{b.target}"
        p = reg.get(b.target)
        typ = TRIGGER if (b.op in TRIGGER_OPS or pin_type.get(src) == TRIGGER) else VALUE
        layer = f"  {b.layer} layer" if b.layer else ""
        # a saved row under a control node mode fills does nothing until it leaves
        under = node_desk is not None and node_desk.under(b)
        view.cables.append(VCable(cable_id(f"set:{b.source}>{b.target}"), src, dst, typ,
                                  ref=b, kind="setter",
                                  off=not b.enabled or p is None or shadowed or under,
                                  label=f"{b.op}{layer}" + ("  (under an invariant control)"
                                                            if shadowed else "")
                                  + (UNDER_NODE_MODE if under else ""),
                                  addr=b.source, inside=inside))
    for h in held:
        word = node_desk.control_word if node_desk is not None else None
        for b in h.rows:
            src = row_pin(b)[0]
            p = reg.get(b.target)
            # onto the node pointed at: where a param's port sits on another node
            # (a frame node's knobs owned elsewhere), the node pointed at gets a port
            # of its own for this row (a pad's row is a route, so it lands where a
            # route does)
            dst = f"{MOD if b.op in MOD_OPS else BASE}:{b.target}"
            at = nodes.get(h.node or "")
            if at is not None and view.pins.get(dst, ("",))[0] != h.node:
                dst = f"{NODE_PIN}:{h.node}|{b.target}"
                if dst not in view.pins:
                    add_port(at, _PortSpec(f"node:{h.node}|{b.target}",
                                       (p.label if p is not None else "") or b.target, IN, VALUE,
                                       group=_sub_group(b.target, p), pins=(dst,),
                                       param=b.target))
            view.cables.append(node_mode_cable(
                h.player, src, dst, word(h.role, b) if word is not None else b.source,
                (p.label if p is not None else "") or b.target, dormant=not h.on_here,
                live=_norm(p), addr=b.source, ref=(h.role, b)))
    keyed = {(b.source, b.target) for b in routes}
    for mid, m in sorted(macros.items(), key=lambda kv: _macro_n(kv[0])):
        src = f"bus:{mid}"
        if src not in view.pins:
            continue
        for s in m.subs:
            if s.depth is None:
                dst, off = f"{BASE}:{s.base}", reg.get(s.base or "") is None
            else:
                dst, off = f"{DEPTH}:{s.depth[1]}", s.depth not in keyed
            view.cables.append(VCable(cable_id(f"sub:{mid}>{dst}"), src, dst, VALUE,
                                      ref=(mid, s), kind="sub", off=off, label=sub_said(s)))
    for m in _modifiers(table):
        for k, addr in enumerate(m.inputs):
            if not addr:
                continue
            src = source_pin(addr)
            dst = f"in:{m.id}.{k}"
            if dst not in view.pins:
                continue
            view.cables.append(VCable(cable_id(f"in:{addr}>{m.id}.{k}"), src, dst,
                                      pin_type.get(src, VALUE), ref=(m, k), kind="input",
                                      off=(addr, m.address) in cut, addr=addr))
    # each sequencer lane's envelope binding, a cable from its
    # lane's pin to the envelope's `fire` — only for a lane that can fire
    # (a step on, or the sequencer running); dormant while it is stopped
    # or the lane muted
    seq_node = nodes.get(SEQ)
    if seq_node is not None:
        running = seq_running(reg)
        for li, env, on, mute in seq_lanes(reg):
            dst = f"{BASE}:{envmod.GROUP}.{env}.fire"
            src = src_pins.get(lane_key(f"{SEQ}:{li}"))
            if src is None or dst not in view.pins or not (on or running):
                continue
            why = "  (muted)" if mute else "" if running else "  (stopped)"
            view.cables.append(VCable(cable_id(f"lane:{li}>{env}"), src, dst, TRIGGER,
                                      ref=(li, env), kind="lane", off=mute or not running,
                                      label=f"lane {li + 1} fires env {env}{why}",
                                      addr=spec_of(SEQ, src).addr))
    # each wire of the section, as it stands, a render cable —
    # `ground`'s from the Ground node, a wire into a
    # window this Mac has not open dormant (it builds nothing)
    windows = {r.name for r in rnodes if isinstance(r, rgraph.Output)}
    for w in frame.all_wires():
        src, dst = f"rout:{w.src}", f"rin:{w.node}/{w.port}"
        if src not in view.pins or dst not in view.pins:
            continue
        shut = (render_graph is not None and kind_of(w.node) == "output"
                and w.node not in windows)
        said = f"no {w.node} this frame" if shut else ""
        # a cable whose maker makes a mask is a mask cable (purple),
        # whatever port takes it — promoted into a picture port too
        # (and a field maker's a field cable, promoted or not)
        typ = (pin_type[src] if pin_type.get(src) in (MASK, FIELD)
               else _takes(kind_of(w.node), w.node).get(w.port, IMAGE))
        # a field into a knob says its depth, as a route does
        knob = rgraph.is_knob_port(w.node, rgraph.wire_node_kind(w.node), w.port)
        view.cables.append(VCable(cable_id(f"wire:{w.src}>{w.node}/{w.port}"), src, dst,
                                  typ, ref=w, depth=w.depth if knob else None,
                                  kind="render", dormant=shut, off=shut, label=said))
    # the meta controller's bus cables, `output.all.<port> →
    # output.<n>.<port>` — each standing one the loadable patch has not cut, into
    # every window on the canvas, but where the loadable patch wires that port
    # itself (its own wire takes it: one wire into a port, always drawn);
    # dormant into a window not open, or while nothing feeds that port of
    # All outputs. A render cable like any: delete cuts it (the loadable patch's)
    owned = {w.dst for w in frame.all_wires()}
    feeds = {w.port for w in frame.all_wires() if w.node == rgraph.ALL_OUTPUTS}
    standing = rgraph.BusCuts() if bus_cuts is None else bus_cuts
    for name in sorted((x for x in refs if kind_of(x) == "output"),
                       key=lambda x: int(x.partition(".")[2])):
        n = int(name.partition(".")[2])
        for w in standing.present(rgraph.bus_wire(n, p) for p in rgraph.BUS_PORTS):
            src, dst = f"rout:{w.src}", f"rin:{w.node}/{w.port}"
            if w.dst in owned or src not in view.pins or dst not in view.pins:
                continue
            shut = render_graph is not None and name not in windows
            idle = w.port not in feeds
            said = (f"no {name} this frame" if shut else BUS_IDLE.format(port=w.port) if idle
                    else BUS_SAID.format(port=w.port, label=label_of(name, slots)))
            view.cables.append(VCable(cable_id(f"bus:{w.src}>{w.node}/{w.port}"), src, dst,
                                      IMAGE, ref=w, kind="render", dormant=shut or idle,
                                      off=shut, label=said))
    # the canvas's default cable, output 1's picture into it, while the
    # loadable patch wires nothing into it (`graph.CANVAS_FOLLOWS`)
    w = rgraph.CANVAS_FOLLOWS
    src, dst = f"rout:{w.src}", f"rin:{w.node}/{w.port}"
    if w.dst not in owned and src in view.pins and dst in view.pins:
        view.cables.append(VCable(cable_id(f"follows:{w.src}>{w.node}/{w.port}"), src, dst,
                                  IMAGE, ref=w, kind="render", label=FOLLOWS_SAID))
    # ---- what is patched; the nodes in column order ----
    hit = {c.src_port for c in view.cables} | {c.dst_port for c in view.cables}
    was, kept.nodes = kept.nodes, {}
    for nid, n in list(nodes.items()):
        mine = specs.get(nid, ())
        key = (_shell(n), tuple(q.key(hit) for q in mine))
        old = was.get(nid)
        if old is not None and old[0] == key and old[1].ref is n.ref:
            ports = old[1].ports                # the same ports, their readings with them
            old[1].__dict__.update(n.__dict__)
            old[1].ports = ports
            n = nodes[nid] = old[1]
        else:
            n.ports = [q.port(hit) for q in mine]
        kept.nodes[nid] = (key, n)
    wires: dict[str, int] = {}                  # each node's cable count
    for c in view.cables:
        for nid in {node_of(view, c.src_port), node_of(view, c.dst_port)}:
            wires[nid] = wires.get(nid, 0) + 1
    for nid, n in nodes.items():
        n.wires = wires.get(nid, 0)
    # a Kinect's point cloud is its own kind of cloud — made of the sensor's depth by
    # the sensor's own calibration, so not one to take for any cloud's — and is titled so
    # (by the device the cloud node names)
    sensor_roles = {str(getattr(d, "role", "")) for d in kinects}
    for name, r in refs.items():
        cloud = nodes.get(f"render:{name}")
        if (cloud is not None and isinstance(r, rgraph.PointCloud)
                and r.role and r.role in sensor_roles):
            cloud.label = cloud.label.replace(LABELS["cloud"], KINECT_CLOUD, 1)
    # which nodes sit with nothing in and out
    named = {b.scale for b in routes if b.scale} | {b.when for b in routes if b.when}
    for n in nodes.values():
        # a node of the section that reaches nothing
        # is drawn faint, and so never idle — it was just added, or it
        # waits to be wired in; a channel with no cable is idle, as an
        # unused macro is, whatever its bin holds
        n.faint = n.kind in FRAME_VKINDS and n.id.partition(":")[2] in gone
        n.unfed = n.faint and n.id.partition(":")[2] in hungry
        n.idle = not n.faint and (is_idle(n, macros, named)
                                  or (n.id == GROUND_ID and not n.wires))
        n.off = effect_off(n, reg)
    for slug, g in (meta_groups or {}).items():
        if not isinstance(g, Mapping):
            continue
        members = [str(m) for m in g.get("members") or ()]
        nid = meta_group_id(str(slug))
        nodes[nid] = VNode(nid, META_GROUP, str(g.get("name") or slug),
                           status=META_GROUP_STATUS.format(ids=", ".join(members) or "no analyzer"))
    view.nodes = list(nodes.values())
    attach_groups(view, groups, table)      # after the nodes and cables
    attach_clusters(view, listed, open_clusters)
    refresh(view, reg, router)
    return view


def routes_held(table, reg: Registry, router: Router | None) -> dict[int, str]:
    """The routes node mode holds off now, by `id`, each with what is true of it after a
    leave: `NODE_MODE_HOLDS` of a route that comes back, `LOOP_OFF` of
    one a loop will cut, and nothing of one that was off already (switched off, or on a param
    no route can move). `Bindings.node_held` is asked once: this is per frame, not per route."""
    held = table.node_held() if getattr(table, "node_desk", None) is not None else None
    if not held:
        return {}
    stays = getattr(router, "modgraph_stays_cut", ()) if router is not None else ()
    out: dict[int, str] = {}
    for b in table.routes():
        if table.node_holds(b, held):
            p = reg.get(b.target)
            if not b.enabled or p is None or not p.modulatable:
                out[id(b)] = ""
            else:
                out[id(b)] = LOOP_OFF if (b.source, b.target) in stays else NODE_MODE_HOLDS
    return out


def route_said(b, table, reg: Registry, cut: bool = False, held: str = "") -> tuple[float, str]:
    """A route's effective depth — `value × scale × Π depth subscribers`,
    the arithmetic `Router.modulate` runs — and the words its hover says:
    the depth, the op, what scales it, its gate, a loop's cut, and `held`:
    what `routes_held` says of it."""
    subs = list(table.depth_subs(b)) if hasattr(table, "depth_subs") else []
    depth = float(b.value)
    said = [f"depth {b.value:+.2f}", b.op]
    if b.scale is not None:
        depth *= _value(reg.get(b.scale))
        said.append(f"× {b.scale}")
    for mid, s in subs:
        mp = reg.get(mid)
        depth *= s.at(float(mp.base)) if mp is not None else 1.0
        said.append(f"× {mid}")
    if b.when is not None:
        said.append(f"while {b.when}")
    if cut:
        said.append(LOOP_OFF)
    if held:
        said.append(held)
    return depth, "  ".join(said)


def sub_said(s) -> str:
    """A macro subscriber's hover words: what it sets and over what span."""
    if s.depth is None:
        return f"base {s.lo:.2f}…{s.hi:.2f}"
    return f"depth of {s.depth[0]} × {s.lo:.2f}…{s.hi:.2f}"


def _macro_n(mid: str) -> int:
    tail = mid.rpartition(".")[2]
    return int(tail) if tail.isdigit() else 0


def _sub_group(pid: str, p: Param | None) -> str:
    """A param port's group on its node — what folds: its param group's
    next segment (`output.2.*` all one; `view.*` by its group), a node's
    by the id rule its node's (`acid.1`, `hands.2`), so a big node lists
    its params in runs."""
    if p is None:
        return ""
    node = rgraph.effect_owner(pid)
    if node is not None:
        return node
    if p.group in ("hands.node", "guide"):
        return node_owner(pid) or p.group
    if p.group in ("fx", "output"):
        seg = pid.split(".")
        return ".".join(seg[:2]) if len(seg) > 2 else p.group
    if p.group == PATTERN_KIND:     # the pattern node's: the selector, the mix and
        # the eight inputs in one run, then its media layer's
        return "media" if pid.rpartition(".")[2].startswith("media_") else PATTERN_KIND
    return p.group


# a param drawn on another group's node than its own: the global trigger sets
# the clock's downbeat, so it is a port of the tempo node (``group:tempo``)
# DEBT: lfo-trigger-id
ON_GROUP = {"lfo.trigger": "tempo"}


def _group_node(nodes: dict[str, VNode], group: str, add_node) -> VNode:
    nid = f"group:{group}"
    # the id keeps the key, a saved layout key; only its title is words
    return nodes.get(nid) or add_node(VNode(nid, "group", group_title(group)))


def refresh(view: View, reg: Registry, router: Router | None,
            collapsed: Callable[[str], bool] | None = None) -> None:
    """This frame's readings on an already built view: each source port's
    and each cable's reading, each param port's effective value, and which
    cables are dormant (`off`, or a source not live), and each route's
    effective depth and words (a macro's depth subscriber turning, a
    depth dragged on ROUTING: `key` leaves the values out, so neither
    rebuilds the view). Cheap: no structure changes. A node `collapsed`
    says true for reads only what its lines show — its
    patched ports, its outputs and a macro's knob — not every port."""
    table = getattr(router, "table", None) if router is not None else None
    cut = set(getattr(router, "modgraph_cut", ()) or ()) if router is not None else set()
    layer_of = getattr(table, "layer_of", None)
    route_rest = routes_held(table, reg, router) if table is not None else {}
    feeds = router.feeds if router is not None else None      # one look a frame, not one a cable
    seen: dict[str, float | None] = {}      # an address's reading is one for the frame

    def read(addr: str) -> float | None:
        if addr not in seen:
            seen[addr] = reading(router, addr, feeds)
        return seen[addr]
    owners = view.source_owners()
    for n in view.nodes:
        if n.layer and layer_of is not None:      # the latch, read each frame
            up = layer_of(n.role or None)
            n.up = up == n.layer
            for port in n.ports:
                port.up = not port.layer or port.layer == up
        shut = collapsed is not None and n.kind != "macro" and collapsed(n.id)
        pick = isinstance(n.ref, rgraph.SwitchNode)     # its summary says its pick
        for port in n.ports:
            if shut and not port.patched and port.direction != OUT and not (
                    pick and port.param is not None):
                continue
            if port.addr is not None:
                port.live = read(port.addr)
            elif port.param is not None:
                port.live = _norm(reg.get(port.param))
    for c, hit in zip(view.cables, owners, strict=True):
        if c.kind == "render":
            continue
        at = c.ref if c.kind == NODE_MODE else None     # (a name: testing `c.ref` narrows it)
        # a knob publishes no lane: what it holds is its param. A pad's row reads one, so
        # its wire follows the stick, and goes dormant with the lane
        knob = c.kind == NODE_MODE and (at is None or at[1].op not in MOD_OPS)
        if knob:
            c.live = _norm(reg.get(at[1].target)) if at is not None else c.live
        elif c.addr is not None:
            c.live = read(c.addr)
        elif c.kind == "sub":
            c.live = _norm(reg.get(c.ref[0]))
            c.label = sub_said(c.ref[1])
        if c.kind == "route" and table is not None:
            b = c.ref
            c.held = route_rest.get(id(b), "")
            c.depth, c.label = route_said(b, table, reg, (b.source, b.target) in cut, c.held)
        grey = False
        if hit is not None and (hit[0].grey or (hit[1] is not None and not hit[1].up)):
            grey = True                  # a lost device, or a desk layer that is down
        c.dormant = c.off or grey or (c.kind != "sub" and not knob and c.live is None)


# ---------------------------------------------------------------- the view as values

def node_ref(r: Any, pad: Any = None) -> NodeRef | None:
    """What live object `r` (a node's `ref`) is, as a `NodeRef`; None for
    none. `pad`: the gamepad adapter the panel draws (`NodeRef.primary`)."""
    if r is None:
        return None

    def word(name: str) -> str:
        try:
            got = getattr(r, name, "")
        except Exception:  # noqa: BLE001 — a device's status may fail to read: no words
            return ""
        return got if isinstance(got, str) else ""
    try:
        channels = tuple(r.channel_names()) if callable(getattr(r, "channel_names", None)) else ()
    except Exception:  # noqa: BLE001 — a line never takes the page down
        channels = ()
    entry = getattr(r, "entry", None)
    io = getattr(r, "io", None)
    return NodeRef(
        types=class_names(r),
        name=word("name"), effect=word("effect"), kind=word("kind"), role=word("role"),
        id=word("id"), status=word("status"), said=word("said"), refused=word("refused"),
        inputs=tuple(str(a) for a in getattr(r, "inputs", ()) or ()),
        subs=tuple(_sub_ref(x) for x in getattr(r, "subs", ()) or () if isinstance(x, Sub)),
        channels=tuple(str(c) for c in channels),
        entry=copy.deepcopy(dict(entry)) if isinstance(entry, Mapping) else {},
        primary=io is not None and io is pad)


def row_ref(b: Binding) -> RowRef:
    """Row `b` as a `RowRef`."""
    return RowRef(b.source, b.target, b.op, float(b.value), bool(b.enabled), b.scale, b.when,
                  str(b.layer or ""), is_meta_row(b))


def _sub_ref(s: Sub) -> SubRef:
    return SubRef(s.base, tuple(s.depth) if s.depth is not None else None, float(s.lo), float(s.hi))


def cable_ref(r: Any) -> Any:
    """What live object `r` (a cable's `ref`, or a part of one) is, as a
    value: a row a `RowRef`, a subscriber a `SubRef`, a modifier a `ModRef`,
    a wire a `WireRef`, a tuple of them a tuple; words and numbers as they are."""
    if r is None or isinstance(r, (str, int, float, bool)):
        return r
    if isinstance(r, Binding):
        return row_ref(r)
    if isinstance(r, Sub):
        return _sub_ref(r)
    if isinstance(r, rgraph.Wire):
        return WireRef(r.src, r.dst, float(r.depth))
    if isinstance(r, modmod.Modifier):
        return ModRef(r.id, r.kind, tuple(r.inputs), str(getattr(r, "address", "") or ""))
    if isinstance(r, tuple):
        return tuple(cable_ref(x) for x in r)
    return None


def node_words(n: VNode, spec: Any = None, clouds: Iterable[str] = ()) -> NodeWords:
    """What the side pane says of node `n` (`NodeWords`), worked out here
    from its id, its object and `spec` (the loaded patch's graph spec) and
    `clouds` (the roles of the registry's cloud devices)."""
    name = n.id.partition(":")[2] if n.id.startswith("render:") else ""
    canvas = (kind_of(name) or "") if name else ""
    pin_name = spec_name(n.id)[0]
    pad_kind = (kind_of(pin_name) or "") if pin_name else ""
    pads = tuple((tuple(f"{pin_name}.{key}" for key in pad.keys), pad.label, pad.flip)
                 for pad in NODE_PADS.get(pad_kind, ()))
    device, devices, listed = "", (), ()
    if is_a(n.ref, "PointCloud") and pin_name:
        listed = tuple(clouds)
        device = next((str(c.device or "") for c in (getattr(spec, "clouds", None) or ())
                       if c.name == pin_name), "")
        devices = (*listed, *((device,) if device and device not in listed else ()), "")
    ref_name = getattr(n.ref, "name", "")
    frame = n.kind in FRAME_VKINDS and bool(name)
    return NodeWords(
        canvas=canvas, head=side_head(n) if n.kind in FRAME_VKINDS else "", pads=pads,
        switch=switch_id(ref_name) if is_a(n.ref, "SwitchNode") and ref_name else "",
        inputs=tuple(f"rin:{ref_name}/{p}" for p in rgraph.SWITCH_PORTS)
        if is_a(n.ref, "SwitchNode") and ref_name else (),
        letter=(rgraph.channel_letter(n.id.partition(":")[2]) or "") if n.kind == "channel" else "",
        device=device, devices=devices, listed=listed,
        needs=needs_input(n) if frame else "",
        never=(drop_refusal(name, n.label) or "") if frame else "",
        asks=inlet_choices(name) if frame else (), source=is_source(name) if frame else False)


def _with(x: VNode | VCable, **changes: Any) -> Any:
    """`dataclasses.replace` for a node or a cable, which have no
    `__post_init__` and hold only their fields: a copy of its fields with
    `changes`, without `replace`'s walk of the class's fields."""
    out = object.__new__(type(x))
    out.__dict__.update(x.__dict__, **changes)
    return out


def values(view: View, *, epoch: int = 0, pad: Any = None, clouds: Iterable[str] = (),
           reuse: Reuse | None = None) -> View:
    """`view` as a client may hold it: the same nodes, cables, groups and
    clusters, each `ref` a value (`node_ref`, `cable_ref`), each node's
    `home` and whether it is `outside` the loadable patch said, each node
    with what its side pane says of it (`node_words`, `clouds` the registry's
    cloud devices) and each cable with its words (`cable_words`) and a field
    wire's depths into a knob (`depth_choices`), no graph
    spec (its wires as `WireRef`, the preset-only nodes `shown`). The ports
    are `view`'s own: `refresh` moves their readings, and `refresh_values`
    the nodes' and cables' onto this copy. `reuse`: what the client's last
    copy kept (`Reuse.copies`): a node's copy is kept while its node is the
    same object with the same fields, its `NodeRef` reads the same and the
    spec, the pad and `clouds` are the same; a cable's while it is made of
    the same, its ref reads the same and its two ends' nodes are kept."""
    clouds = tuple(clouds)
    kept = reuse if reuse is not None else Reuse()
    was_nodes, was_cables = kept.copies, kept.cable_copies
    kept.copies, kept.cable_copies = {}, {}
    made: set[int] = set()                      # the nodes whose copy is kept

    def valued(n: VNode) -> VNode:
        ref = node_ref(n.ref, pad)
        if ref is not None and is_a(n.ref, "PointCloud"):
            ref = replace(ref, said=getattr(n, "said", ""))
        key = (id(n), _shell(n, _COPIED), ref, id(view.spec), pad is None or id(pad), clouds)
        old = was_nodes.get(n.id)
        if old is not None and old[0] == key and old[1].ports is n.ports:
            made.add(id(n))
            got = old[1]
            got.up = n.up                       # (its reading, as `refresh_values` copies it)
        else:
            got = _with(n, ref=ref, home=home(n), outside=outside(n),
                        words=node_words(n, view.spec, clouds))
        kept.copies[n.id] = (key, got)
        return got
    nodes = {id(n): valued(n) for n in view.nodes}

    def end(pin: str) -> int:
        hit = view.pins.get(pin)
        n = view.node(hit[0]) if hit is not None else None
        return id(n) if n is not None and id(n) in made else 0

    def copied(c: VCable) -> VCable:
        ref = cable_ref(c.ref)
        key = (c.id, c.src_port, c.dst_port, c.type, c.kind, c.off, c.addr, c.inside,
               c.depth if c.kind == "render" else None, ref, end(c.src_port), end(c.dst_port))
        old = was_cables.get(c.id)
        if old is not None and key[-1] and key[-2] and old[0] == key:
            got = old[1]
            got.live, got.depth, got.label, got.dormant, got.held = (     # its readings
                c.live, c.depth, c.label, c.dormant, c.held)
        else:
            got = _with(c, ref=ref, words=cable_words(view, c),
                        depths=tuple(depth_choices(c.ref)) if (
                            c.kind == "render" and c.depth is not None) else ())
        kept.cable_copies[c.id] = (key, got)
        return got
    cables = {id(c): copied(c) for c in view.cables}

    def node(n: VNode) -> VNode:
        got = nodes.get(id(n))
        return got if got is not None else valued(n)

    def rows(held: Mapping[str, list[VCable]]) -> dict[str, list[VCable]]:
        return {pin: [cables.get(id(c)) or replace(c, ref=cable_ref(c.ref),
                                                   words=cable_words(view, c)) for c in cs]
                for pin, cs in held.items()}
    groups = [replace(g, members=[node(m) for m in g.members], rows=rows(g.rows),
                      nodes=list(g.nodes), kept_by_host=copy.deepcopy(list(g.kept_by_host)))
              for g in view.groups]
    clusters = [replace(c, head=node(c.head), members=[node(m) for m in c.members],
                        rows=rows(c.rows))
                for c in view.clusters]
    wires = view.spec.all_wires() if view.spec is not None else ()
    return View(nodes=list(nodes.values()), cables=list(cables.values()), pins=dict(view.pins),
                groups=groups, clusters=clusters,
                wires=tuple(WireRef(w.src, w.dst, float(w.depth)) for w in wires),
                shown=patch_only(view), loaded=view.spec is not None, epoch=epoch)


def refresh_values(held: View, view: View) -> None:
    """This frame's readings of `view` (`refresh`) onto `held`, the copy
    `values` made of it: each node's layer being up, each cable's reading,
    depth, words, whether it is dormant and what node mode holds of it. The
    ports are shared."""
    for a, b in zip(view.nodes, held.nodes, strict=True):
        b.up = a.up
    for c, d in zip(view.cables, held.cables, strict=True):
        d.live, d.depth, d.label, d.dormant, d.held = c.live, c.depth, c.label, c.dormant, c.held


def groups_key(groups: Any) -> tuple:
    """What the loaded patch's `groups` entries are made of, cheaply compared
    each read: a group made, opened, renamed or spawned is a new view."""
    return tuple((g.get("id"), g.get("name"), tuple(g.get("nodes") or ()), bool(g.get("open")),
                  g.get("patch"), len(g.get("kept_by_host") or ()))
                 for g in groups or () if isinstance(g, dict))


def interfaces(devices: Any, opened: Iterable[str]) -> frozenset[str]:
    """Of the node ids `opened`, those of an interface (an ``audio-in``
    device of `devices`), whose analyzers are drawn: expanding any other
    node leaves the view as it is."""
    asked = frozenset(opened)
    if not asked:
        return frozenset()
    mine = {f"device:{getattr(d, 'role', '')}" for d in devices or ()
            if getattr(d, "kind", "") == "audio-in"}
    return frozenset(asked & mine)


def key(table: Bindings, reg: Registry, router: Router | None, devices,
        render_graph, spec) -> tuple:
    """What `build` is made of, cheaply compared each frame: the rows (by
    identity and the fields that make cables), the macros' and the
    modifiers' serials, the registry's add / remove serial, each device's
    status and port count, the render graph and the spec, every effect's
    on switch (an off effect is idle). The page builds
    a new view only when this moves."""
    rows = tuple((id(b), b.source, b.target, b.op, b.enabled, b.scale, b.when)
                 for b in table.bindings)          # not `value`: `refresh` follows a depth
    node_desk = getattr(table, "node_desk", None)
    subs = tuple((mid, len(m.subs), m.label) for mid, m in
                 (getattr(table, "macros", {}) or {}).items())
    devs: tuple = ()
    if devices is not None:
        out = []
        for d in devices:
            try:
                out.append((getattr(d, "role", ""), d.status, len(d.sources),
                            d.source if getattr(d, "kind", "") == "analyzer" else ""))
            except Exception:  # noqa: BLE001
                out.append((getattr(d, "role", ""), "error", 0, ""))
        devs = tuple(out)
    labels = getattr(router, "labels", {}) if router is not None else {}
    return (id(table), rows, getattr(table, "macros_serial", 0), subs,
            getattr(table, "modifiers_serial", 0), getattr(reg, "serial", len(reg)),
            devs, id(render_graph), id(spec),
            tuple(labels.get("lfo") or ()), tuple(labels.get("env") or ()),
            frozenset(getattr(router, "modgraph_cut", ()) or ()) if router is not None else (),
            effect_switches(reg), seq_key(reg), channel_bins(reg),
            node_desk.key() if node_desk is not None else ())


def seq_key(reg: Registry) -> tuple:
    """What the sequencer's binding cables are made of, for
    `key`: each lane's envelope, whether a step is on and its mute, and the
    transport — a step toggled from the grid or the APC40 rebuilds the view
    only when it moves a lane between empty and not."""
    if f"{seqmod.GROUP}.run" not in reg:
        return ()
    return (seq_running(reg), tuple(seq_lanes(reg)))


# ---------------------------------------------------------------- layout

# the canvas's units (`SCALE`, `COL_W`, `ROW_H`, `HEAD_H`, `BAND_AIR`, `GAP`) are `graphmodel`'s


CAMERA_DROP = float(round(15 * ROW_H))   # the camera's row under the chain's: past a shape's thumbnail


def chain_layout(names: Iterable[str], at: tuple[float, float]) -> dict[str, list[int]]:
    """Render nodes `names` laid left to right from `at` (layout units),
    one column (`COL_W`) apart on one row: their layout map entries by
    canvas id (a starter's group)."""
    x, y = at
    return {f"render:{n}": [round(x + i * COL_W), round(y)] for i, n in enumerate(names)}


def new_layout(at: tuple[float, float]) -> dict[str, list[int]]:
    """A new loadable patch's layout from `at`: the scene chain
    (`NEW_CHAIN`), the picture flowing left to right, its camera under the shape."""
    laid = chain_layout(NEW_CHAIN, at)
    laid[f"render:{NEW_CAMERA}"] = [round(at[0]), round(at[1] + CAMERA_DROP)]
    return laid


# which kinds may sit idle (`is_idle`): a node of any other kind is always
# drawn — a modifier just picked (it is dropped onto a cable next), a
# render node, a connected device, an analyzer's device, a placeholder (it has rows)
IDLE_KINDS = ("macro", "lfo", "env", SEQ, "group", "device")
# No group node is always drawn: each idles like any group.
ALWAYS_DRAWN: tuple[str, ...] = ()


def effect_off(n: VNode, reg: Registry | None) -> bool:
    """Is render node `n` an effect switched off (`<effect>.on` false
    when the view is built)? Not `Effect.on(frame)`: a mix at 0 or the
    stack bypassed would reshape the chain mid-show."""
    if not isinstance(n.ref, rgraph.Effect) or reg is None:
        return False
    p = reg.get(f"{n.ref.effect}.on")
    return p is not None and not bool(p.value)


def channel_bins(reg: Registry) -> tuple:
    """Which channels hold anything, for `key` and `picture_choices`: a bin
    filled or emptied on the MEDIA page rebuilds the view."""
    media = getattr(reg, "media", None)
    chans = getattr(media, "channels", None) or {}
    return tuple(c for c, ch in chans.items() if any(getattr(ch, "bin", ())))


def effect_switches(reg: Registry) -> tuple:
    """Every effect's on switch, for `key`: turning one on or off from the
    FX page rebuilds the view (an off effect's title is quiet)."""
    group = getattr(reg, "group", None)
    params = group("fx") if group is not None else ()
    return tuple((p.id, bool(p.value)) for p in params if p.id.endswith(".on"))


def is_idle(n: VNode, macros: Mapping[str, Macro] | None = None,
            named: Iterable[str] = ()) -> bool:
    """Does node `n` sit with nothing in and nothing out — not drawn by
    default? No cable starts or ends on it (`VNode.wires`), no
    route names one of its params as its `scale` or its sources as its
    `when` (`named`: neither is drawn as a cable), and: a macro has no
    label and no subscriber (an idle knob of the meta controller's eight — the picker
    names one to bring it on); an LFO and a group node are idle on that
    alone; a device only while it is lost or off (grey, not a placeholder:
    a connected device is drawn even unmapped — it says the meta controller has it),
    never an analyzer's, resting or not (its node is the one way to open it),
    nor an interface's (the one node its analyzers stand under).
    A render node is never idle: an effect switched off stays drawn (`VNode.off`)."""
    if n.kind not in IDLE_KINDS or n.wires or n.id in ALWAYS_DRAWN:
        return False
    names = set(named)
    if any(p.param in names or p.addr in names for p in n.ports):
        return False
    if n.kind == "macro":
        m = (macros or {}).get(n.id)
        return m is None or m.empty
    if n.kind == "device":
        return (n.grey and not n.placeholder
                and getattr(n.ref, "kind", "") not in ("analyzer", "audio-in"))
    return True


NODE_PIN = "node"          # the pin such a cable lands on when its param's port is another node's
UNDER_NODE_MODE = "  (under node mode)"
LOOP_OFF = "off: a loop needs a delay"


def patch_only(view: View) -> frozenset[str]:
    """The ids of the nodes the **preset only** view draws:
    the loadable patch section's own nodes (`frame_names`, as ``render:<name>``),
    every node with a cable to one of them (whatever its kind: an LFO routed
    to an effect, a controller bound to a param are drawn, so a moving
    param shows its source; controllers, modulation and macros with no
    cable to the section are not) and whatever feeds those, to full depth
    (LFO → modifier → param draws the LFO; downstream stays one
    hop, so a controller's other bindings pull nothing else in), every
    output — All outputs and each window, wired or not: they are where a
    picture is wired to, so one the loadable patch no longer reaches must stay on
    the canvas to be wired again; a Kinect's node, an analyzer's and an
    interface's (no cable needed: each is where its panel opens) — and, the same way, every media channel: a channel always exists, empty or not, and is where a file
    is dropped or a source picked and what a picture is wired from.
    Only a drawing choice: nothing in `view` is changed. A view with no
    section (`view.spec` None) draws everything. Worked out once a view."""
    return view.memo("patch_only", lambda: _patch_only(view))


def _patch_only(view: View) -> frozenset[str]:
    if view.shown is not None:             # a client's view: worked out where it was built
        return view.shown
    if view.spec is None:
        return frozenset(n.id for n in view.nodes)
    have = {n.id: n for n in view.nodes}
    shown = {f"render:{name}" for name in frame_names(view.spec)} & have.keys()
    ends = [(node_of(view, c.src_port), node_of(view, c.dst_port)) for c in view.cables]
    section = set(shown)                 # one hop either way from the section itself
    for a, b in ends:
        for x, y in ((a, b), (b, a)):
            if x in section and y in have:
                shown.add(y)
    feeds: dict[str, set[str]] = {}      # … then upstream of all that, to full depth
    for a, b in ends:
        feeds.setdefault(b, set()).add(a)
    todo = list(shown)
    while todo:
        for x in feeds.get(todo.pop(), ()):
            if x in have and x not in shown:
                shown.add(x)
                todo.append(x)
    shown |= {nid for nid, n in have.items() if n.kind in ("output", "channel")}
    # a Kinect's point cloud is no lane, so its node has no cable to the loadable patch, and
    # its control panel is that node's side pane: it is drawn, as an output is; so is an
    # analyzer's, whose node is the one way to open it, wired or not, and an interface's
    shown |= {nid for nid, n in have.items()
              if n.kind == "device"
              and getattr(n.ref, "kind", "") in ("kinect", "kinect2", "analyzer", "audio-in")}
    # a group's members are the loadable patch's (a group holds nothing
    # of the meta controller's: `patches.groupable`), so a group is drawn, open or folded
    shown |= {n.id for g in view.groups for n in g.members}
    return frozenset(shown)


def outside(n: VNode) -> bool:
    """Is node `n` outside the loadable patch: the meta controller's own (a
    device, the analyzer, a source, a meta controller group's node — `home`)
    or one of its render kinds (a window, All outputs, a media channel:
    `FIXTURE_KINDS`)? A patch wires to such a node and never holds it; the
    canvas marks its title (`ui_graph.OUTSIDE_ICON`)."""
    return n.kind in patches.FIXTURE_KINDS or home(n) == META_SECTION


def home(n: VNode) -> str:
    """Which layout map holds node `n`'s position: the loadable patch's for what
    a loadable patch holds (modifiers, macros, the render nodes, a performance
    group's node, the LFOs,
    the envelopes and the sequencer: a bank's membership is loadable patch
    content), the meta controller's for its own nodes (devices — a layered desk's every
    node, a placeholder — sources, the analyzer, the outputs, a meta controller
    group's node)."""
    if n.kind in ("modifier", "macro", "render", "channel", *BANK_SCHEMES, SEQ):
        return PATCH_SECTION
    if n.kind == "group":
        group = n.id.partition(":")[2]
        return PATCH_SECTION if group in PATCH_GROUPS else META_SECTION
    return META_SECTION


def split(view: View, positions: Mapping[str, Any]) -> tuple[dict, dict]:
    """`positions` (node id → (x, y)) as the loadable patch's map and the meta controller's,
    by each node's `home`; ids no node of the view has are left out."""
    pre: dict[str, list[float]] = {}
    ses: dict[str, list[float]] = {}
    for n in view.nodes:
        xy = positions.get(n.id)
        if xy is None:
            continue
        (pre if home(n) == PATCH_SECTION else ses)[n.id] = [round(float(xy[0])), round(float(xy[1]))]
    return pre, ses


# ---------------------------------------------------------------- a legible graph
#
# **Every node starts collapsed** — its
# title and at most five short lines (`summary`), no row per port — and
# **one wire between two collapsed nodes**, however many params are mapped
# between them (`VBundle`, `wiring`). **An expanded node's cables leave
# its own ports**: a port wired to a collapsed node has a wire to that
# node's stub, where the wires from the other ports meet it, so an
# expanded node shows which of its ports are patched. A collapsed node has
# one pin pair, an ``in`` and an ``out`` stub (`stub_in`, `stub_out`) on
# its title line: the bundles end there, and so does a render cable (image
# / geometry / mask: few, kept one wire each) whose end is collapsed. A drag
# onto a stub lands on one of that node's ports, picked from a list
# (`land_choices`), through `Edit.connect` unchanged. Presentation only:
# nothing here changes a row.



def cable_words(view: View, c: VCable) -> str:
    """One cable as a bundle's hover lists it: "<source port> → <param>"."""
    src, dst = view.owner(c.src_port), view.owner(c.dst_port)
    port = src[1] if src and src[1] else None     # the row's words, the port's first
    a = row_words(c.addr or c.src_port, lambda _s: port.name if port is not None else None)
    b = (dst[1].param or dst[1].name) if dst and dst[1] else c.dst_port.partition(":")[2]
    return f"{a} → {b}"




def land_choices(view: View, edit, fixed: str, nid: str
                 ) -> list[tuple[str, str, str, str | None]]:
    """A drag from pin `fixed` let go on collapsed node `nid`'s stub: the
    pins of that node it could land on, as (pin, label, port group, why
    `Edit.connect` would refuse it — None when it would act or ask). From
    an output pin, the node's input pins (a param's `mod` / `base` /
    `depth` stub, a modifier's input, a render port); from an input pin,
    its output pins. `edit` is the page's `Edit` (None: nothing refused)."""
    n = view.node(nid)
    if n is None:
        return []
    out: list[tuple[str, str, str, str | None]] = []
    from_out = is_output(fixed)
    for port in n.ports:
        if (port.direction == OUT) == from_out:
            continue
        for pin in port.pins:
            stub = pin_kind(pin) if port.param is not None else ""
            label = f"{port.name} · {stub}" if stub else port.name
            src, dst = (fixed, pin) if from_out else (pin, fixed)
            why = edit.refusal(src, dst) if edit is not None else None
            out.append((pin, label, port.group, why))
    return out


# ---------------------------------------------------------------- groups
#
# A group is a region of the loaded patch — the loadable patch's `groups` entries — drawn
# on GRAPH as one node: folded, its members are not drawn and neither is
# a cable with both ends inside; every cable with one end inside is drawn
# re-ended at the group node — a picture cable at one typed pin each, a
# control row or a crossing route at its member param's row, a member's lane
# going out at one pin per lane — so nothing that crosses the edge is
# folded away. Open, every member and cable is drawn as if there were no
# group, inside a titled region. What crosses is `patches`' classifier
# (`select`, `crossing`, `side`, `sub_side`, `input_side`): the pins a
# folded group shows are the ports a patch saved from it would have.
# Presentation only: the renderer never hears the word.

NOTHING_TO_GROUP = "nothing to group"
NO_GROUP = "no group {gid}"
META_GROUP_DELETED = "{name} deleted: {ids} left the meta controller"
META_GROUP_FILE_GONE = "patch {patch} is not in the library: nothing to update"
META_GROUP_STATUS = "the meta controller's · {ids}"
NO_LOADABLE_GROUPS = "no patch is loaded: nothing to group"
GROUP_NEEDS_NAME = "a group needs a name"
GROUP_MOVED = "{node} left {other} for this group"
GROUPED = "grouped {n} node{s} as {name}"
UNGROUPED = "{name} taken apart: its {n} node{s} stay where they are"
GROUP_DELETED = "{name} deleted, with its {n} node{s}"
GROUP_PART_KEPT = "{name}: {n} stayed ({why})"
LEFT_GROUP = "{node} left {name}"
LEFT_EMPTY = "{node} left {name}, the last of it: the group is gone"
# a patch spawned, spliced, wired as saved; a group saved as one
PATCH_SIDE, LOADABLE_SIDE = "patch", "preset"     # a conflict's two answers (the sheet's)
NO_LOADABLE_SPAWN = "no patch is loaded: nothing to spawn into"
SPAWN_STALE = "the loadable patch changed while the sheet was up: spawn {name} again"
SPAWNED = "spawned {name}: {n} node{s}, its pins open — nothing wired to the loadable patch"
SPLICED = "spliced {name} into {s} → {d}"
KEPT_SAID = "{n} row{s} kept by the loadable patch"
WIRED_AS_SAVED = "wired as saved: {wires}"
PORT_TAKEN = "{port} is taken"
NO_HOST_NODE = "no node {name}"
NO_WAS = "{port}: the patch says nothing it was wired to"
NOTHING_OPEN = "no pin of {name} is open"
# the explicit chip that takes a taken port over, and the words a press says
# when the chip no longer holds
TAKE_OVER_CHIP = "wire as saved, replacing"
TAKE_OVER_COUNT = "{n} cables"
TAKE_OVER_NAMED = 3        # a chip names this many cuts, a line each; past it, the count
TAKE_OVER_TIP = ("Wire each open pin as the patch was saved, and cut what feeds a port it "
                 "needs: the node it came from stays on the canvas, not re-wired. One undo step.")
TAKE_OVER_CUTS = "It cuts: {words}"
TAKE_OVER_WIRES = "It wires: {wires}"
TAKE_OVER_REFUSED = "Still refused: {why}"
CUT_SAID = "cut {cuts}"
TAKE_OVER_UNDO = "wire {name} as saved, replacing {cuts}"
TAKE_OVER_STALE = ("the loadable patch changed under that chip: nothing cut — read {name}'s chip "
                   "again")
SAVED_PATCH = "saved {name} as a patch"
UPDATED_PATCH = "updated patch {name}"
PATCH_NEEDS_NAME = "a patch needs a name"
PATCH_EXISTS = "a patch named {name} exists — Update patch, or another name"
PATCH_NO_LIBRARY = "no library: the patch has nowhere to be saved"
# a group holds any node the loadable patch saves; the save is where what a
# patch cannot carry (a lane envelope) is refused
SAVE_REFUSED = "{name} not saved as a patch: {why}"
DEVICES_GONE = "{roles} not among this Mac's devices, nor in the patch it came from"
FIXTURE_KINDS = patches.FIXTURE_KINDS   # always there: the meta controller's own nodes
# …and All outputs, whose kind is its own, so an outlet lands on it with
# nothing yet wired in: what a patch's wire may name though no section does
ALWAYS_KINDS = (*FIXTURE_KINDS, rgraph.ALL_OUTPUTS)


def attach_groups(view: View, entries, table) -> None:
    """`view.groups` from the loadable patch's `groups` entries: each
    entry's members the view has and a group may hold (`patches.groupable`; a
    node already in an earlier group stays there), its boundary classified
    over the view's cables by `patches`' rule. A group with no member left
    (its nodes deleted since: the save leaves them out) is not drawn."""
    view.groups = []
    have = {n.id: n for n in view.nodes}
    taken: set[str] = set()
    for e in entries or ():
        if not isinstance(e, Mapping) or not isinstance(e.get("id"), str):
            continue
        ids = [x for x in e.get("nodes") or () if isinstance(x, str)]
        mem, _ = patches.groupable(view.spec, table, ids)
        ok = set(mem.canvas())
        keep = [cid for cid in dict.fromkeys(ids) if cid in ok and cid in have
                and cid not in taken]
        if not keep:
            continue
        taken |= set(keep)
        g = VGroup(e["id"], str(e.get("name") or e["id"]), list(ids), [have[c] for c in keep],
                   open=bool(e.get("open")), patch=e.get("patch") or None,
                   kept_by_host=list(e.get("kept_by_host") or ()))
        mem, _ = patches.groupable(view.spec, table, keep)
        _boundary(view, g, mem)
        _open_pins(view, g, e)              # a spawn's host ports, still open
        view.groups.append(g)


def _boundary(view: View, g: VGroup, mem) -> None:
    """Group `g`'s pins, re-endings and inside cables (`attach_groups`)."""
    where_w = {(w.src, w.dst): where for w, where in patches.crossing(view.spec, mem.render)}
    ins: dict[str, VPort] = {}      # picture inlets by the member port they go into
    outs: dict[str, VPort] = {}     # picture outlets by cable
    lanes: dict[str, VPort] = {}    # member lanes going out, by their pin
    rows: dict[str, VPort] = {}     # rows into a member param or input, by key
    inside: set[str] = set()

    def pin_for(store: dict, key: str, direction: str, name: str, typ: str,
                real: str, param: str | None = None) -> str:
        port = store.get(key)
        if port is None:
            pin = group_pin(g.id, direction, key)
            port = store[key] = VPort(pin, name, direction, typ, patched=True, param=param)
            g.real[pin] = real
        return port.id

    def label(pin: str) -> str:
        hit = view.owner(pin)
        if hit is None or hit[1] is None:
            return pin.partition(":")[2] or pin
        return f"{hit[0].label} {hit[1].name}"

    for c in view.cables:
        if c.kind == "render":
            w = c.ref
            where = where_w.get((getattr(w, "src", None), getattr(w, "dst", None)))
            if where == patches.INSIDE:
                inside.add(c.id)
            elif where == patches.INTO:
                key = c.dst_port.partition(":")[2]
                g.ends[c.id] = (None, pin_for(ins, key, IN, f"{label(c.dst_port)} ← {w.src}",
                                              c.type, c.dst_port))
            elif where == patches.OUT:
                g.ends[c.id] = (pin_for(outs, c.id, OUT, f"{w.src} → {w.dst}", c.type,
                                        c.src_port), None)
            continue
        side = None
        if c.kind == NODE_MODE:
            # by where it lands, not whose param it is: the cable lands on the node
            # pointed at (`NODE_PIN`)
            hit = view.owner(c.dst_port)
            if c.ref is not None and hit is not None and any(n is hit[0] for n in g.members):
                side = patches.CONTROL
        elif c.kind in ("route", "setter") and isinstance(c.ref, Binding):
            b = c.ref
            if patches.touches(mem, b.source, b.target):
                side = patches.side(mem, b.source, b.target)
        elif c.kind == "sub":
            mid, s = c.ref
            side = patches.sub_side(mem, mid, s.base if s.depth is None else s.depth[1])
        elif c.kind == "input":
            m, _k = c.ref
            side = patches.input_side(mem, m.id, c.addr)
        elif c.kind == "lane":
            _li, env = c.ref
            pid = f"{envmod.GROUP}.{env}.fire"
            if patches.touches(mem, c.addr, pid):
                side = patches.side(mem, c.addr, pid)
        if side is None:
            continue
        if side == patches.INSIDE:
            inside.add(c.id)
        elif side == patches.OUT:
            g.ends[c.id] = (pin_for(lanes, c.src_port, OUT, label(c.src_port), c.type,
                                    c.src_port), None)
        else:                       # a control row, or a host lane / macro onto a member
            hit = view.owner(c.dst_port)
            param = hit[1].param if hit is not None and hit[1] is not None else None
            # (a `NODE_PIN` stands for itself: the node pointed at's, the param's stub its owner's)
            own = c.dst_port.startswith(f"{NODE_PIN}:")
            key = f"param:{param}" if param and not own else c.dst_port
            name = (hit[1].name if hit is not None and hit[1] is not None else c.dst_port)
            real = f"{MOD}:{param}" if param and not own else c.dst_port
            g.ends[c.id] = (None, pin_for(rows, key, IN, name, c.type, real, param))
    g.ports = [*ins.values(), *outs.values(), *lanes.values(), *rows.values()]
    g.inside = frozenset(inside)
    by_id = {c.id: c for c in view.cables}
    for cid, (a, b) in g.ends.items():
        g.rows.setdefault(a or b, []).append(by_id[cid])
    pics = [p for p in outs.values() if p.type == IMAGE]
    if pics:
        src = g.real[pics[-1].id]
        g.thumb = view.pins.get(src, ("",))[0] or None
        g.thumb_pin = pin_picture(view, src)


def attach_clusters(view: View, devices, open_ids: Iterable[str] = ()) -> None:
    """`view.clusters` from the listed `devices`: one for each `audio-in`
    device that has a node and at least one analyzer device with a node
    whose `source` is its role. An analyzer of an internal source (audio,
    mic, file, mix) or of an interface the list lacks is in no cluster: it
    stays a device node of its own. A cluster is folded unless its interface
    node's id is in `open_ids`; folded, its interface node's ports are the
    outlets (`VCluster`) and its analyzers' cables are re-ended at them."""
    view.clusters = []
    have = {n.id: n for n in view.nodes}
    listed = list(devices or ())
    opened = set(open_ids)
    for d in listed:
        if getattr(d, "kind", "") != "audio-in":
            continue
        head = have.get(f"device:{getattr(d, 'role', '')}")
        if head is None:
            continue
        kids = [have[f"device:{a.role}"] for a in listed
                if getattr(a, "kind", "") == "analyzer"
                and getattr(a, "source", "") == d.role and f"device:{a.role}" in have]
        if not kids:
            continue
        c = VCluster(head.id, head, kids, open=head.id in opened)
        head.children = len(kids)
        if not c.open:
            _outlets(view, c)
        view.clusters.append(c)


@dataclass(frozen=True)
class Removal:
    """What deleting device nodes takes out of the meta controller: `roles`
    (in the registry's order: an interface before its analyzers) and `dormant`, the rows
    of the loaded patch that are live now and name a removed analyzer's lanes
    (``lane@<role>:...``, as source or gate) and rest while it is gone."""

    roles: tuple[str, ...]
    dormant: int


def device_removal(devices, nids: str | Iterable[str], rows=(),
                   resting: Iterable[str] = ()) -> Removal | None:
    """The removal that deleting node `nids` (``device:<role>``, one or several)
    means over the listed `devices` and the patch's `rows` (anything with a
    `source`, and perhaps a `when` and `enabled`): an `audio-in` device takes
    its analyzers with it (entries whose `source` is its role), an analyzer goes
    alone, and a role asked for twice goes once. A row that is switched off, or
    reads an analyzer in `resting` (off), is not counted: it rests
    already. None when no node is a device the registry holds or none can be removed;
    one that cannot is left out. Nothing is changed."""
    listed = list(devices or ())
    ids = [nids] if isinstance(nids, str) else list(nids)
    kinds = {str(getattr(d, "role", "")): getattr(d, "kind", "") for d in listed}
    asked = [n[len("device:"):] for n in ids if n.startswith("device:")]
    asked = [r for r in dict.fromkeys(asked) if kinds.get(r) in ("audio-in", "analyzer")]
    if not asked:
        return None
    analyzers = [r for r in asked if kinds[r] == "analyzer"]
    for d in listed:
        if (getattr(d, "kind", "") == "analyzer" and getattr(d, "source", "") in asked
                and kinds.get(getattr(d, "source", "")) == "audio-in"):
            analyzers.append(str(d.role))
    analyzers = list(dict.fromkeys(analyzers))
    gone = {*analyzers, *(r for r in asked if kinds[r] == "audio-in")}
    quiet = set(resting)
    lanes = tuple(f"lane@{r}:" for r in analyzers if r not in quiet)
    live = [b for b in rows if getattr(b, "enabled", True)]
    dormant = sum(1 for b in live
                  if str(getattr(b, "source", "")).startswith(lanes)
                  or str(getattr(b, "when", None) or "").startswith(lanes)) if lanes else 0
    return Removal(tuple(r for r in kinds if r in gone), dormant)


REMOVED = "removed from the meta controller: {roles}"
REMOVE_CANCELLED = "nothing removed"
REMOVE_NAMES = {"audio-in": "{role} (interface)", "analyzer": "{role} (analyzer)"}
REMOVE_LOSES = "Every patch loses:"


def removal_names(devices, removal: Removal) -> dict[str, str]:
    """Each role `removal` takes out, as the removal question names it:
    "scarlett (interface)", "scar-1 (analyzer)"."""
    kinds = {str(getattr(d, "role", "")): str(getattr(d, "kind", "")) for d in devices or ()}
    return {r: REMOVE_NAMES[kinds[r]].format(role=r) for r in removal.roles}


def resting_words(n: int) -> str:
    """"3 routes in this patch will rest until a device of those roles is listed
    again"; "" for none."""
    if n <= 0:
        return ""
    return (f"{n} route{'' if n == 1 else 's'} in this patch will rest until a device of "
            f"{'that role is' if n == 1 else 'those roles is'} listed again; "
            "other patches' rows rest too")


def unlist_devices(registry, roles: Iterable[str], control=None) -> list[str]:
    """Take `roles` out of the meta controller in one edit
    (`detected.DeviceSet.remove_many`: its analyzers, and an interface no analyzer
    taps any more) and relist the registry once (`DeviceRegistry.relist`).
    The roles are worked out again from the device set as it is now: an analyzer of
    a removed interface that arrived since the question was asked goes with
    it, and none is left listening to an interface that is gone. `control`'s
    band patches (`control.Control.forget`) let go of each removed analyzer.
    The routes that read their lanes stay in the patch, resting. Returns the
    roles that went. No undo step: the analyzers are not the patch's."""
    store = getattr(registry, "store", None)
    if store is None:
        return []
    asked = list(roles)
    boards = {r for r in asked
              if any(e.get("role") == r and e.get("kind") == "audio-in" for e in store.raw)}
    gone = store.remove_many([*asked, *(str(e["role"]) for e in store.raw
                                        if e.get("kind") == "analyzer" and e.get("source") in boards)])
    if gone:
        registry.relist()
        for r in gone:
            if control is not None and hasattr(control, "forget"):
                control.forget(r)
    return list(gone)


def _outlets(view: View, c: VCluster) -> None:
    """Folded cluster `c`'s outlets: a port on the interface's node for each
    analyzer lane a cable leaves, the cable re-ended there."""
    where = {n.id: i for i, n in enumerate(c.members)}
    lanes: dict[str, VPort] = {}
    order: dict[str, tuple[int, int]] = {}
    for cab in view.cables:
        hit = view.owner(cab.src_port)
        if hit is None or hit[0].id not in where or hit[1] is None:
            continue
        port = lanes.get(cab.src_port)
        if port is None:
            pin = group_pin(c.id, OUT, cab.src_port)
            port = lanes[cab.src_port] = VPort(pin, f"{hit[0].label} {hit[1].name}", OUT,
                                               cab.type, patched=True)
            order[pin] = (where[hit[0].id], hit[0].ports.index(hit[1]))
            c.real[pin] = cab.src_port
        c.ends[cab.id] = (port.id, None)
        c.rows.setdefault(port.id, []).append(cab)
    c.ports = sorted(lanes.values(), key=lambda p: order[p.id])
    c.head.ports = list(c.ports)


def pin_picture(view: View, pin: str) -> str | None:
    """The render node that makes the picture on output pin `pin`, when it
    isn't the pin's canvas node: a segment's `fg` or `bg` (`rout:segment.fg`
    is `segment.<n>.fg`, a node the build makes; the canvas node's own thumbnail
    is its matte). None for any other pin."""
    name = pin.removeprefix("rout:")
    return name if name != pin and rgraph.segment_pin(name) is not None \
        and rgraph.WIRED_MAKES.get(kind_of(name)) == IMAGE else None


def group_words(view: View, g: VGroup) -> list[str]:
    """A group's boundary in words (the side pane, the hover): its picture
    pins by type ("in: picture · out: picture"), then each row's cables as
    a bundle lists them ("cc:0:48 → acid.2.speed")."""
    noun = {IMAGE: "picture", GEOMETRY: "geometry", MASK: "mask", FIELD: "field",
            rgraph.CAMERA: "camera"}
    pics = [p for p in g.ports if p.type in RENDER_TYPES]
    lines = []
    if pics:
        lines.append(" · ".join(f"{'in' if p.direction == IN else 'out'}: {noun[p.type]}"
                                for p in pics))
    for p in g.ports:
        if p.type in RENDER_TYPES:
            continue
        lines += [cable_words(view, c) for c in g.rows.get(p.id, ())]
    return lines


def group_params(g: VGroup) -> list[str]:
    """The ids group `g`'s members' params live under — a render node's
    param prefix (``acid.2``, ``hands.2``), a modifier's, a voice's, a
    macro's id — what `devices.wants_for` keeps a group's rows by (the group
    node's status line)."""
    out = []
    for n in g.members:
        name = n.id.partition(":")[2] if n.id.startswith("render:") else ""
        out.append(rgraph.param_prefix(name) if name else n.id)
    return out


def kept_words(row: Any) -> str:
    """A row a spawn's conflict sheet kept for the loadable patch (the
    `kept_by_host` entries), in words: "K1 kept by the preset" — the
    entry's own `words` (the control as the sheet said it: a desk knob by
    its glyph) where it has them."""
    if isinstance(row, Mapping):
        said = row.get("words")
        if isinstance(said, str) and said:
            return f"{said} kept by the loadable patch"
        src = row.get("source") or row.get("control_or_source") or "?"
        return f"{row_words(str(src))} kept by the loadable patch"
    return f"{row} kept by the loadable patch"


# ---- a spawn's open pins, a patch's boundary in words ----

OPEN_PIN = "{id} · open (was {was})"


def _members_named(entry: Mapping) -> set[str]:
    """The render node names a group entry holds (``render:acid.2`` → ``acid.2``)."""
    return {cid.partition(":")[2] for cid in entry.get("nodes") or ()
            if isinstance(cid, str) and cid.startswith("render:")}


def open_ports(spec, entry: Mapping) -> list[dict]:
    """The host ports a spawn left open on group `entry`
    (its session-only ``ports``, `patches.Landing.ports` as landed — never
    saved) that are open still: an inlet whose member port nothing is
    wired into, an outlet whose member does not yet feed the port it was
    saved feeding (that one wire, so a member feeding another
    port leaves this one reachable; an outlet that names no such port, none
    to match, while its member sends nothing out of the group).
    Picture, geometry and mask ports only (a value port is a row, landed
    or kept with the rows). Pure."""
    ports = entry.get("ports") if isinstance(entry, Mapping) else None
    if not ports:
        return []
    wires = list(spec.all_wires()) if spec is not None else []
    out = []
    for p in ports:
        if not isinstance(p, Mapping) or p.get("type") not in RENDER_TYPES:
            continue
        if isinstance(p.get("to"), str) and rgraph.is_many_port(p["to"]):
            # the scene's geometry takes several; its other wires
            # leave this one open
            free = not any(w.dst == p["to"] and w.src == p.get("was") for w in wires)
        elif isinstance(p.get("to"), str):
            free = not any(w.dst == p["to"] for w in wires)
        elif isinstance(p.get("from"), str):
            was, inside = p.get("was"), _members_named(entry)
            free = not any(w.src == p["from"] and (w.dst == was if isinstance(was, str) and was
                                                   else w.node not in inside) for w in wires)
        else:
            free = False
        if free:
            out.append(dict(p))
    return out


def port_said(port: str, slots=()) -> str:
    """A wire's far end as the canvas titles it (`label_of`, `slots` for a
    window's name): a window's and All outputs' picture their title alone ("All
    outputs"), any other port the title and the port ("Composite over")."""
    head, _, name = port.rpartition(".")
    title = label_of(head, slots)
    if name == "image" and kind_of(head) in ("output", rgraph.ALL_OUTPUTS, rgraph.CANVAS):
        return title
    return f"{title} {name}"


def source_said(src: str, slots=()) -> str:
    """A wire's near end as the canvas titles it: "acid 2", "Scene cover"."""
    node = rgraph.pin_node(src) or src
    title = label_of(node, slots)
    return title if node == src else f"{title} {src[len(node) + 1:]}"


@dataclass(frozen=True)
class TakeOver:
    """What one press of the take-over chip would do to a group:
    the very section it read (`spec`, a landing makes a new one), the cables
    it cuts (`words`: the same, as the canvas titles them), the wires it lands
    and what stays refused. The chip's lines come from here, and a press hands
    the chip's plan back to be checked."""
    gid: str
    name: str
    spec: Any
    cuts: tuple[tuple[str, str], ...]
    words: tuple[str, ...]
    wires: tuple[str, ...]
    refused: tuple[str, ...] = ()

    @property
    def lines(self) -> tuple[str, ...]:
        """The chip's words, a line each so the pane's width can hold them:
        every cut named, or past `TAKE_OVER_NAMED` the count (the hover has
        them all)."""
        if len(self.cuts) > TAKE_OVER_NAMED:
            return (TAKE_OVER_CHIP, TAKE_OVER_COUNT.format(n=len(self.cuts)))
        return (TAKE_OVER_CHIP, *self.words)

    @property
    def tip(self) -> str:
        """All of what a press does: every cut, every wire, what stays refused."""
        return "\n".join((TAKE_OVER_TIP, TAKE_OVER_CUTS.format(words=", ".join(self.words)),
                          TAKE_OVER_WIRES.format(wires=", ".join(self.wires)),
                          *([TAKE_OVER_REFUSED.format(why="; ".join(self.refused))]
                            if self.refused else [])))


# ---- the group verbs, as the control API lands them ----

# verb → the edit it is: the loaded patch's groups (membership, name, open),
# and a spawn's open pins wired as saved (taking ports over or not)
GROUP_EDITS = ("group", "ungroup", "delete_group", "rename_group", "open_group", "leave", "wire_saved",
               "take_over")


class _DryGroups:
    """What the group verbs edit of a loaded patch, copied: a dry run edits
    this and writes nothing (`dry_groups`). Its library is the loaded patch's,
    read alone: the meta controller's groups a dry verb asks after."""

    def __init__(self, lp: Any):
        self.groups = copy.deepcopy(list(getattr(lp, "groups", None) or ()))
        self.group_high = getattr(lp, "group_high", 0)
        self.lib = getattr(lp, "lib", None)


def dry_groups(e: Edit) -> Edit:
    """`e` made to ask, not land: `Edit.dry`, and its loaded patch's groups a
    copy, so a group verb run on it writes nothing."""
    e.dry = True
    if e.loaded_patch is not None:
        e.loaded_patch = _DryGroups(e.loaded_patch)
    return e


def take_over_values(plan: TakeOver | None) -> dict[str, Any] | None:
    """The take-over chip's plan as a client reads it: no live object. A
    press hands back its ``cuts`` and ``wires`` (`group_verb`'s ``take_over``);
    ``stale`` is what a press the chip no longer offers is refused with."""
    if plan is None:
        return None
    return {"gid": plan.gid, "name": plan.name, "lines": list(plan.lines), "tip": plan.tip,
            "cuts": [list(c) for c in plan.cuts], "wires": list(plan.wires),
            "stale": TAKE_OVER_STALE.format(name=plan.name)}


def group_verb(e: Edit, verb: str, gid: str, args: Mapping[str, Any]) -> str | dict[str, Any]:
    """Group verb `verb` (`GROUP_EDITS`) on group `gid` through `e`: a refusal
    in words, nothing written, or what landed besides `e.said`: ``group`` the
    new group's id, ``refused`` the words for what was left out or stayed
    refused while the rest landed. ``take_over`` lands only the plan the chip
    showed (``cuts``, ``wires``): one that moved since is refused
    (`TAKE_OVER_STALE`). Pushes the step only through `e.push`."""
    if verb == "group":
        entry, said = e.group(args.get("nodes") or (), args.get("name"))
        if entry is None:
            return "; ".join(said)
        return {"group": entry["id"], "refused": "; ".join(said)}
    if verb == "ungroup":
        why = e.ungroup(gid)
    elif verb == "delete_group":
        why = e.delete_group(gid)
    elif verb == "rename_group":
        why = e.rename_group(gid, args["name"])
    elif verb == "open_group":
        why = e.set_open(gid, bool(args["on"]))
    elif verb == "leave":
        why = e.leave_groups((str(m[0]), str(m[1])) for m in args["moves"])
    else:
        steps: list[str] = []
        push = e.push

        def step(label: str) -> None:
            steps.append(label)
            if push is not None:
                push(label)
        e.push = step
        try:
            if verb == "wire_saved":
                why = e.wire_as_saved(gid)
            else:
                plan = e.take_over_of(gid)
                if (plan is None or [list(c) for c in plan.cuts] != list(args["cuts"])
                        or list(plan.wires) != list(args["wires"])):
                    g = e._group(gid)
                    return TAKE_OVER_STALE.format(name=g["name"] if g is not None else gid)
                why = e.wire_taking_over(plan)
        finally:
            e.push = push
        if not steps or (not e.dry and not e.said):    # nothing to wire, or the landing refused
            return why or NOTHING_OPEN.format(name=gid)
        return {"refused": why or ""}
    return why if why is not None else {}


def _open_pins(view: View, g: VGroup, entry: Mapping) -> None:
    """Group `g`'s open pins (every host port is an open
    pin on the group node): one per `open_ports` entry, typed, its drag
    landing on the member's own port (`real`) — appended to its pins."""
    for p in open_ports(view.spec, entry):
        if "to" in p:
            node, _, port = p["to"].rpartition(".")
            pin, real, direction = (group_pin(g.id, IN, f"open:{p['id']}"),
                                    f"rin:{node}/{port}", IN)
        else:
            pin, real, direction = (group_pin(g.id, OUT, f"open:{p['id']}"),
                                    f"rout:{p['from']}", OUT)
        if g.port(pin) is not None:
            continue
        g.ports.append(VPort(pin, OPEN_PIN.format(id=p["id"], was=p.get("was", "?")),
                             direction, p["type"]))
        g.real[pin] = real








def patch_words(doc: Mapping, names: Callable[[str], str | None] | None = None) -> str:
    """A patch's boundary in words, for the browser: "in:
    picture · out: picture · wants: K1, right hand y, analyzer 1" — its picture
    ports by direction and type, then every control-side source its rows and
    modifiers read, once, in `routing.row_words`' words (`names`: the
    desk's glyph, as `cable_words` passes the port's name). Pure."""
    p = patches.read(doc)
    ins, outs = patch_pins(p.ports)
    parts = [f"in: {PICTURE_NOUNS[x['type']]}" for x in ins]
    parts += [f"out: {PICTURE_NOUNS[x['type']]}" for x in outs]
    own = p.members
    wants: list[str] = []
    srcs = [r.get("source") for r in (*p.routes, *p.desk)]
    for m in p.modifiers:
        ins_ = m.get("in")
        srcs += [ins_] if isinstance(ins_, str) else list(ins_ or ())
    for src in srcs:
        if not isinstance(src, str) or not src or not patches.is_control_source(src):
            continue
        if own.own_lane(src) or is_macro(src):
            continue
        w = row_words(src, names)
        if w not in wants:
            wants.append(w)
    if wants:
        parts.append("wants: " + ", ".join(wants))
    return " · ".join(parts)


# ---------------------------------------------------------------- editing
#
# `Edit` turns a gesture on the canvas — a cable dragged from one pin to
# another, a cable deleted, a modifier dropped onto a cable, a node picked
# or deleted — into the binding table's own calls (`Bindings.add`,
# `replace_owner`, `move_route`, `remove`, `bind`, the macros' subscribers,
# `add_modifier` / `set_modifiers` / `remove_modifier`), so undo (which
# watches the table), the loadable patch's dirt, the referee and the meta controller /
# loadable patch split are what they are for ROUTING. Each request returns what the
# table call returned, a `Refusal` (the words the page shows, nothing
# changed) or an `Ask` (the target has a performer: the page puts up the
# same Replace / Keep prompt ROUTING does, `ui_routing.ask`, and *Replace*
# runs `commit`) or a `learn.PairAsk` (a pair whose poles have rows:
# `ui_routing.ask_pair`).
#
# **The seam with the render-graph edits**: a request is
# dispatched by the type of the pins it joins. Value and trigger pins are
# this section's (`connect_value`, `disconnect_value`, `remove_value_node`);
# an image, geometry or mask pin, a render cable or a render node goes to
# the render method beside them — `Edit.wire(src, dst)`,
# `Edit.unwire(cable)`, `Edit.remove_render_node(node id)`, and
# optionally `Edit.wire_refusal(src, dst)` for the drag's feedback —
# looked up by name (`_render`; a plain-words refusal from them becomes a
# `Refusal`). `RENDER_NOT_YET` is said only by an Edit without them.

RENDER_NOT_YET = "render cables: not yet"
# the words a refusal says
NOT_A_PORT = "not a port"
HAND_NO_BASE = "a hand sets no base; aim at mod"
NO_BASE = "{what} sets no base; aim at mod"
DESK_NO_MOD = "{what} sets a base, not a performer; aim at base"
MACRO_NO_MOD = "a macro sets a base or scales a depth; aim at base or a depth stub"
MACRO_NO_MACRO = "a macro cannot set a macro"
ONLY_MACRO_DEPTH = "only a macro scales a route's depth; drag from a macro"
NO_ROUTE_DEPTH = "no route lands on {pid}: nothing to scale"
NOT_MODULATABLE = "{label} is not modulatable: no performer may drive it"
NO_PARAM = "no param {pid}"
ALREADY = "already patched"
SELF_LOOP = "a modifier cannot read itself (a loop)"
MACRO_NO_LANE = "a macro is no lane: it cannot feed a modifier"
NO_LANE = "{what} is no lane: it cannot feed a modifier"
KEY_ROWS = "keys are the meta controller's rows: map them on ROUTING"
MOD_ONLY_ROUTE = "a modifier goes onto a route or a modifier's input"
ROUTE_END = "a route's end moves to another param's mod"
META_ROW = "{what} is the meta controller's: edit it on ROUTING"
SHIFT_NODE = ("{addr} on the SHIFT node is the meta controller's: "
              "map it on ROUTING")
NO_SUCH_MOD = "no modifier {kind}"
# the banks' nodes and the sequencer's bindings
LANE_ENV_KEPT = "{label} is a sequencer lane's envelope: it stays (an extra one can go)"
BANK_FULL = "{k} {what}, the most there can be: delete one to add another"


def bank_refusal(bank, scheme: str) -> str | None:
    """Why the picker may not add a voice to `bank`: `BANK_FULL` at the
    cap, else the bank's own reason (`modbank.Bank.refusal`: its ids used
    up), or None."""
    why = bank.refusal()
    if why is not None and len(bank) >= bank.MAX:
        return BANK_FULL.format(k=len(bank), what=BANK_WORDS[scheme][1])
    return why
NO_BANK = "no {what} bank on this deck"
LANE_BOUND = "lane {lane} fires env {env} already"

# a continuous scheme's noun for the refusals ("a hand sets no base")
NOUNS = {"hand": "a hand", "hands": "the hands", "lane": "an analyzer", "lfo": "an LFO",
         "env": "an envelope", SEQ: "a sequencer lane",
         "mod": "a modifier", "axis": "a stick", "pair": "a pair of pad buttons",
         "ext": "an outside lane"}
DESK_NOUNS = {"cc": "a desk knob", "note": "a desk button", "pitch": "a desk fader",
              "pad": "a pad button", "hat": "the D-pad", "key": "a key"}


class Refusal(str):
    """A request the table did not take, in the words the page shows."""


@dataclass
class Ask:
    """The target has a performer (`Owned`): `old` holds it, `new` asks;
    *Replace* runs `commit` (`Bindings.replace_owner`, which reads the
    owner at that moment). Nothing has changed yet."""

    old: Binding
    new: Binding
    commit: Callable[[], Any]
    target: str | None = None       # a row in the table moving onto `target` (`Edit.move`)


def _scheme(addr: str) -> str:
    return base_scheme(addr.partition(":")[0])


def _noun(addr: str) -> str:
    return NOUNS.get(_scheme(addr), f"a {_scheme(addr)} source")


def _desk_noun(addr: str) -> str:
    return DESK_NOUNS.get(_scheme(addr), f"a {_scheme(addr)} control")


class Edit:
    """The canvas's edits on one table. `view` is the page's current view
    (the pins' types, the sources' addresses, whether a source is centred,
    the cable a drag picked up); `router` resolves lanes and rests (None:
    addresses compare as strings). `profile` is the desk's profile module,
    duck-typed, for the desk learn a MIDI cable into `base` goes through
    (the page passes `apc40`, as the panel's click-to-map does)."""

    def __init__(self, table: Bindings | None = None, reg: Registry | None = None,
                 router: Router | None = None, view: View | None = None, profile=None, *,
                 graph=None, render=None, push: Callable[[str], None] | None = None):
        self.table, self.reg, self.router, self.view = table, reg, router, view
        self.profile = profile
        # the render edits: the loadable patch's `GraphSection` they land
        # through, the renderer's last graph (canvas pins → names), the undo
        # step pushed before a landing (the page: `undo.push(label,
        # load=True)`; None: none), the last edit's words
        self.graph, self.render, self.push = graph, render, push
        self.said = ""
        self.added = ""         # the node the last add or insert made (its name)
        # the nodes the last starter added, left to right (each
        # placed by the page from where the menu opened)
        self.placed: tuple[str, ...] = ()
        self.made: tuple[str, ...] = ()     # the canvas ids the last `add_picked` made
        self.slots = ()         # the meta controller's outputs (a window's name in the words)
        # the meta controller (`library.MetaState`); the bus cables cut are the loaded
        # patch's (`loadable.LoadedPatch.bus`, a `graph.BusCuts`)
        self.show = None
        # the loaded `loadable.LoadedPatch`, whose `groups` and
        # `layout` the group verbs edit (None: no group verb lands)
        self.loaded_patch = None
        self.spawned = None     # the group entry the last spawn landed
        # the device set's entries as they stand (`DeviceSet.raw`), for a
        # group's device members at its save; none: only the patch's own
        self.device_entries: Callable[[], Iterable[dict]] = tuple
        # every landing only checked, nothing landed (`_land`): a verb with no `dry` of its own
        # asked whether it would land, as the control API does before a batch
        self.dry = False

    # ---- the render graph: each returns None (done; its
    # words in `said`) or a refusal in words, nothing changed ----

    def wire(self, src_port: str, dst_port: str, dry: bool = False) -> str | None:
        """A picture (or, into `scene.geometry`, geometry) from `src_port`
        into `dst_port`: a wire of the section. `dry`: only say whether it
        may be."""
        return render_wire(self, src_port, dst_port, dry)

    def wire_refusal(self, src_port: str, dst_port: str) -> str | None:
        """Why `wire` would refuse, changing nothing (the drag's words)."""
        return self.wire(src_port, dst_port, dry=True)

    def set_depth(self, w: rgraph.Wire, depth: float) -> str | None:
        """How deep field wire `w` into a knob goes (`set_wire_depth`)."""
        return set_wire_depth(self, w, depth)

    def unwire(self, cable, dst: str | None = None) -> str | None:
        """Take a render cable (a `VCable`, or its two ends; one port's
        name alone: whatever is wired into it) out of the graph — any wire
        of the section."""
        return render_unwire(self, cable, dst)

    def add_node(self, kind: str, file: str | None = None, **settings) -> str | None:
        """The picker (`picker`): a frame node (once each), a
        hands node, an effect (its lowest free node, `acid.1` when
        nothing in the section holds the file, switched on), a
        slot on an instance (`file`: `add_slot`), a composite, a switch, a
        delay, resize, echo (`file`: its index) and dream — each on no wire
        (unreached, faint, until one is wired). The new node's name is
        `added`."""
        return render_add(self, kind, file, **settings)

    def starter(self, which: str = "scene", cable=None) -> str | None:
        """A starter (`STARTERS`): its pre-wired group in one
        landing — `cable` (a picture cable: a `VCable` or its two ends) the
        picture a tracers or dream starter is laid on. The nodes it added,
        left to right, are `placed`."""
        return render_starter(self, which, cable)

    def insert_node(self, cable, kind: str, file: str | None = None,
                    inlet: str | None = None) -> str | None:
        """A cable's insert ▸: a new node of `kind` (an effect
        `file`; a composite, a switch, a delay, a resize, the dream, the
        look-back, a cut, a segment, the pattern:
        `INSERT_PORTS`) made and spliced into picture cable `cable` (a
        `VCable`, or its two ends: pins or the section's names) in one
        landing (one undo step): `src → new.<inlet>`, `new → dst`. A kind
        with several inlets is asked which (`inlet`), never guessed. The
        new node's name is `added`."""
        return render_insert(self, cable, kind, file, inlet)

    def insert_effect(self, cable, file: str) -> Refusal | None:
        """Effect `file` onto picture cable `cable` — `insert_node`
        for an effect: `src → new.image`, `new → dst`, one landing —
        its lowest free node (`acid.1` when nothing in the section holds
        the file), switched on in the same step."""
        why = render_insert(self, cable, "effect", file)
        return Refusal(why) if why is not None else None

    def switch_channels(self, port: str) -> str | None:
        """The picker's "switch over the channels ▸ faces media" — a new
        switch over `channel.a … h` into `port` (`pattern.1.media`) at the channel that fed it, one
        undo step (`render_channel_switch`). The switch's name is `added`."""
        return render_channel_switch(self, port)

    def place_node(self, cable, name: str, inlet: str | None = None) -> str | None:
        """Any picture node `name` (`INSERT_PORTS`: a free node
        dropped on a cable, or one lifted out of its place with ⌘ —
        reordering the run is this) taken out of wherever its picture goes,
        the wires either side of it closed over it, and put onto `cable`
        — one landing. A node with several inlets takes the cable's
        picture into `inlet`, asked first; a source (a channel) feeds the
        port instead of what did. A kind that never splices is refused in
        words."""
        return render_place(self, cable, name, inlet)

    def place_effect(self, cable, name: str) -> Refusal | None:
        """Effect instance `name` onto `cable` — `place_node` for
        an effect."""
        why = render_place(self, cable, name)
        return Refusal(why) if why is not None else None

    def drop_node(self, node: str) -> str | None:
        """Delete a render node — any node of the section: its
        entry and every wire on it go, in one undo step; a window's wires
        go (it is the meta controller's); the camera is the look's one."""
        return render_drop(self, node)

    remove_render_node = drop_node          # N3's name for it (`remove_node`)

    def slots_on(self, effect: str) -> list[str]:
        """Effect instance `effect`'s slots past the first, as the landed
        section declares them (an effect's menu lists them)."""
        return slot_names(_spec(self), effect)[1:]

    def set_node(self, node: str, **settings) -> str | None:
        """A node's setting kept on its entry: a composite's `blend`."""
        return render_set(self, node, **settings)

    def set_key(self, node: str, on: bool) -> str | None:
        """Black is clear on picture node `node`, or off — the
        section's `keys` (`render_key`)."""
        return render_key(self, node, on)

    def set_cloud_device(self, node: str, device: str) -> str | None:
        """Point-cloud node `node` names `device` ("" none), by hand
        (`set_cloud_device`)."""
        return set_cloud_device(self, node, device)

    # ---- what a pin is ----

    def _port(self, pin: str) -> VPort | None:
        hit = self.view.owner(pin) if self.view is not None else None
        return hit[1] if hit is not None else None

    def type_of(self, pin: str) -> str:
        """A pin's signal type: the view's, else by its prefix."""
        port = self._port(pin)
        if port is not None:
            return port.type
        return IMAGE if pin_kind(pin) in ("rout", "rin") else VALUE

    def is_render(self, *pins: str) -> bool:
        """Does a request on `pins` belong to the render graph (N4's)?"""
        return any(pin_kind(p) in ("rout", "rin") or self.type_of(p) in RENDER_TYPES
                   for p in pins)

    def address(self, pin: str) -> str | None:
        """The source address an ``out:`` pin reads."""
        if pin_kind(pin) != "out":
            return None
        port = self._port(pin)
        if port is not None and port.addr:
            return port.addr
        return pin.partition(":")[2] or None

    def _centred(self, pin: str) -> bool:
        port = self._port(pin)
        return bool(port is not None and port.bipolar)

    def _same_lane(self, a: str, b: str) -> bool:
        if a == b:
            return True
        if self.router is None:
            return False
        la = self.router.lane(a)
        return la[1] >= 0 and la == self.router.lane(b)

    def _render(self, name: str, *args):
        """N4's method `name` (`wire`, `unwire`, `remove_render_node`), or
        the refusal until it lands."""
        fn = getattr(self, name, None)
        if fn is None:
            return Refusal(RENDER_NOT_YET)
        res = fn(*args)
        # N4's methods refuse in plain words: a Refusal to the page
        return Refusal(res) if isinstance(res, str) and not isinstance(res, Refusal) else res

    @staticmethod
    def ordered(a: str, b: str) -> tuple[str, str]:
        """(output, input): a drag may start at either end."""
        return (b, a) if is_output(b) and not is_output(a) else (a, b)

    def _param(self, pid: str) -> Param | None:
        p = self.reg.get(pid)
        if p is None:
            return None
        real = getattr(self.reg, "real", None)
        return real(p) if real is not None else p

    # ---- a cable dragged ----

    def connect(self, src_port: str, dst_port: str):
        """A cable dragged from `src_port` to `dst_port` (either order).
        Dispatched by type: a render pin is N4's (`wire`). Between two
        input pins — a cable's end picked up where it lands and dropped on
        another — the cable moves (`move`). A sequencer lane's pin onto an
        envelope's ``fire`` base stub rebinds the lane (`bind_lane`)."""
        if self.is_render(src_port, dst_port):
            return self._render("wire", *self.ordered(src_port, dst_port))
        bound = self._binding(*self.ordered(src_port, dst_port))
        if bound is not None:
            return self.bind_lane(*bound)
        if is_output(src_port) == is_output(dst_port):
            return self.move(src_port, dst_port)
        return self.connect_value(*self.ordered(src_port, dst_port))

    def refusal(self, src_port: str, dst_port: str) -> str | None:
        """Why `connect` would refuse, changing nothing (the drag's words
        while it is held); None when it would act or ask."""
        if self.is_render(src_port, dst_port):
            if getattr(self, "wire", None) is None:
                return RENDER_NOT_YET
            check = getattr(self, "wire_refusal", None)
            return check(*self.ordered(src_port, dst_port)) if check is not None else None
        if is_output(src_port) == is_output(dst_port):
            return self._move_refusal(src_port, dst_port)
        bound = self._binding(*self.ordered(src_port, dst_port))
        if bound is not None:
            return self._bind_refusal(*bound)
        return self._value_refusal(*self.ordered(src_port, dst_port))

    # ---- a sequencer lane's envelope ----

    def _binding(self, src: str, dst: str) -> tuple[int, int] | None:
        """(0-based lane, envelope id) when `src` is a sequencer lane's pin
        and `dst` an envelope's ``base:env.<n>.fire`` — a binding, not a
        route (a route from the lane lands on ``mod``); else None."""
        if pin_kind(dst) != BASE:
            return None
        head, n, tail = ([*dst.partition(":")[2].split("."), "", "", ""])[:3]
        if head != envmod.GROUP or tail != "fire" or not n.isdecimal():
            return None
        hit = self.view.owner(src) if self.view is not None else None
        if hit is None or hit[0].kind != SEQ or hit[1] is None or not hit[1].addr:
            return None
        addr = hit[1].addr
        if self.router is not None:
            li = self.router.lane(addr)[1]
        else:
            tail_i = addr.partition(":")[2]
            li = int(tail_i) if tail_i.isdecimal() else -1
        return (li, int(n)) if 0 <= li < seqmod.LANES else None

    def _bind_refusal(self, lane: int, env: int) -> str | None:
        pid = f"{seqmod.GROUP}.{lane + 1}.env"
        p = self.reg.get(pid) if self.reg is not None else None
        if p is None:
            return NO_PARAM.format(pid=pid)
        if f"{envmod.GROUP}.{env}.fire" not in self.reg:
            return NO_PARAM.format(pid=f"{envmod.GROUP}.{env}.fire")
        if round(float(p.value)) == env:
            return LANE_BOUND.format(lane=lane + 1, env=env)
        return None

    def bind_lane(self, lane: int, env: int):
        """Sequencer lane `lane` (0-based) fires envelope `env` from now on:
        its ``seq.<l>.env`` param set — the fixed link the sequencer calls,
        no row. (lane, env), or a Refusal when it may not be."""
        why = self._bind_refusal(lane, env)
        if why is not None:
            return Refusal(why)
        self.reg[f"{seqmod.GROUP}.{lane + 1}.env"].set(env)
        return (lane, env)

    def _value_refusal(self, src: str, dst: str) -> str | None:
        kind, pid = pin_kind(dst), dst.partition(":")[2]
        skind = pin_kind(src)
        if skind not in ("out", "bus") or kind not in (MOD, BASE, DEPTH, "in"):
            return NOT_A_PORT
        addr = self.address(src)
        if kind == "in":
            return self._input_refusal(skind, addr, pid)
        p = self._param(pid)
        if p is None:
            return NO_PARAM.format(pid=pid)
        if skind == "bus":
            return self._macro_refusal(src.partition(":")[2], kind, p)
        if addr is None:
            return NOT_A_PORT
        scheme = addr.partition(":")[0]
        if kind == DEPTH:
            return ONLY_MACRO_DEPTH
        if kind == MOD:
            if not is_continuous(scheme):
                return KEY_ROWS if _scheme(addr) == "key" else DESK_NO_MOD.format(
                    what=_desk_noun(addr))
            why = meta_refusal(p.id)
            if why is not None:
                return why
            if not p.modulatable:
                return NOT_MODULATABLE.format(label=p.label or p.id)
            cur = self.table.owner(p.id)
            if cur is not None and self._same_lane(cur.source, addr):
                return ALREADY
            return None
        # into base: a setter row, for a desk control or a pad button only
        if is_continuous(scheme):
            noun = _noun(addr)
            return HAND_NO_BASE if noun == "a hand" else NO_BASE.format(what=noun)
        if _scheme(addr) == "key":
            return KEY_ROWS
        if p.id == SAVE_PARAM:
            return learnmod.SAVE_REFUSAL
        if Binding(addr, p.id).is_midi:
            # the global layer is never a Learn target, so a
            # drag from the SHIFT node is refused whatever the latch
            port = self._port(src)
            if port is not None and port.layer == GLOBAL_LAYER:
                return SHIFT_NODE.format(addr=addr)
            why = learnmod.blocked(self.table, addr)
            if why is not None:
                return learnmod.blocked_words(addr, why)
            # what is left would land in the patch layer
            return meta_refusal(p.id)
        return None

    def _input_refusal(self, skind: str, addr: str | None, pid: str) -> str | None:
        mid, _, k = pid.rpartition(".")
        m = self.table.modifier(mid)
        if m is None or not k.isdigit() or int(k) >= len(m.inputs):
            return NOT_A_PORT
        if skind == "bus":
            return MACRO_NO_LANE
        if addr is None:
            return NOT_A_PORT
        if not is_continuous(addr.partition(":")[0]):
            return NO_LANE.format(what=_desk_noun(addr))
        if modmod.id_of(addr) == mid:
            return SELF_LOOP
        if m.inputs[int(k)] and self._same_lane(m.inputs[int(k)], addr):
            return ALREADY
        return None

    def _macro_refusal(self, mid: str, kind: str, p: Param) -> str | None:
        if kind == MOD:
            return MACRO_NO_MOD
        m = self.table.macros.get(mid)
        if kind == BASE:
            if is_macro(p.id):
                return MACRO_NO_MACRO
            why = base_refusal(p.id, self.reg)
            if why is not None:
                return why
            if m is not None and any(s.base == p.id for s in m.subs):
                return ALREADY
            return None
        r = self._route_on(p.id)
        if r is None:
            return NO_ROUTE_DEPTH.format(pid=p.id)
        if m is not None and any(s.depth == (r.source, r.target) for s in m.subs):
            return ALREADY
        return None

    def connect_value(self, src: str, dst: str):
        """`src` (an output pin: a source's ``out:``, a macro's ``bus:``)
        into `dst` (a param's ``mod`` / ``base`` / ``depth`` stub, a
        modifier's ``in``)."""
        why = self._value_refusal(src, dst)
        if why is not None:
            return Refusal(why)
        kind, pid = pin_kind(dst), dst.partition(":")[2]
        if kind == "in":
            mid, _, k = pid.rpartition(".")
            return self.set_input(mid, int(k), self.address(src))
        if pin_kind(src) == "bus":
            return self.subscribe(src.partition(":")[2], kind, pid)
        addr = self.address(src)
        p = self._param(pid)
        if kind == MOD:
            if _scheme(addr) == PAIR_SCHEME and (p.kind is not Kind.CONTINUOUS or p.integer):
                return self._pair_step_row(addr, p)
            return self._add(self.route_for(src, p))
        return self._setter(addr, p)

    def route_for(self, src: str, p: Param) -> Binding:
        """The route a cable from `src` into `p`'s mod makes: the hand
        learn's row (`learn.row_for`) — a push at the hands' Learn depth
        (`hands.learn_depth`) where the source or the param is centred,
        else the `position` fader at 1; from a band lane a push at
        `learn.LANE_DEPTH` and from an LFO a push at `learn.PUSH_DEPTH`
        on any continuous param; from an envelope or a pad's trigger into a
        continuous param, a push about the base at its headroom. Route from ▸
        (`ui_graph.route_from`) lands the same."""
        addr = self.address(src)
        depth = None
        if _scheme(addr) == "hand":
            hd = self.reg.get("hands.learn_depth")
            depth = float(hd.value) if hd is not None else None
        return learnmod.row_for(addr, p, centred=self._centred(src), depth=depth)

    def _add(self, b: Binding):
        table = self.table

        def land():
            try:
                return table.add(b)
            except Owned as e:
                return Ask(e.existing, b, lambda: table.replace_owner(b))
            except ValueError as e:
                return Refusal(str(e))
        if table.refusal(b) is not None:      # no question over a row that cannot land
            return land()
        return learnmod.propose_row(table, b, land, lambda: table.replace_owner(b))

    def _pair_step_row(self, addr: str, p: Param):
        """A pair's cable onto a stepped param: a route's lane, resting at 0.5,
        would park it mid-throw, so the row Learn pair lands, through
        a Learn of its own, as `_setter`'s."""
        lane = self.router.lane if self.router is not None else None
        lrn = learnmod.Learn(self.reg, self.table, lane=lane)
        lrn.arm(p.id, learnmod.PAIR_WANT)
        if not lrn.learn_pair(addr) or lrn.refused:
            return Refusal(lrn.last or f"{addr} did not land on {p.id}")
        if lrn.pair_ask is not None:
            return lrn.pair_ask
        return next((b for b in reversed(self.table.bindings)
                     if b.source == addr and b.target == p.id), None)

    def _setter(self, addr: str, p: Param):
        """A desk control or a pad button into `p`'s base: the row the
        desk learn makes (`Learn.learn_control`: a patch-layer row through
        `bind(write=False)`) or the pad learn (`Learn.learn_pad_button`:
        the meta controller's row, `meta.desk` written) — through a Learn of
        its own, so the rules are theirs and nothing of the panel's learn
        (an armed param, a held question) is touched. One undo step (the
        learn's own)."""
        lane = self.router.lane if self.router is not None else None
        lrn = learnmod.Learn(self.reg, self.table, lane=lane)
        lrn.arm(p.id)
        landed = (lrn.learn_control(addr, self.profile) if Binding(addr, p.id).is_midi
                  else lrn.learn_pad_button(addr))
        if not landed:
            return Refusal(lrn.last or f"{addr} did not land on {p.id}")
        return next((b for b in reversed(self.table.bindings)
                     if b.source == addr and b.target == p.id), None)

    def subscribe(self, mid: str, kind: str, pid: str) -> Sub:
        """A macro's cable: into `pid`'s base (a base subscriber from where
        the param sits to its fader's end, `routing.base_sub` — ROUTING's
        "+ base") or onto the depth of the route landing on `pid` (a depth
        subscriber over 0…1 — ROUTING's "+ depth")."""
        if kind == BASE:
            s = base_sub(self._param(pid))
        else:
            r = self._route_on(pid)
            s = Sub(depth=(r.source, r.target), lo=0.0, hi=1.0)
        self.table.macros.setdefault(mid, Macro()).subs.append(s)
        self.table.macros_serial += 1
        return s

    def _route_on(self, pid: str) -> Binding | None:
        """The route a `depth:<pid>` stub stands for: the param's performer,
        else its first route (a sleeping one)."""
        return self.table.owner(pid) or next(iter(self.table.routes_to(pid)), None)

    def set_input(self, mid: str, k: int, source: str | None):
        """Modifier `mid`'s input `k` reads `source` ("" / None: none) —
        N1's path (`ui_routing.set_modifier_input`): the modifier replaced
        whole, its params at their bases. Returns `set_modifiers`' notes."""
        return self.table.set_modifier_input(mid, k, source, self.reg)

    # ---- a cable's end moved ----

    def _cable_at(self, pin: str) -> VCable | None:
        """The cable ending on input pin `pin` (a route's ``mod``, a
        modifier's ``in``) — the one a drag from that pin picks up: on a
        `mod` stub the param's performer's (`Bindings.owner`) before a
        sleeping route on the same param."""
        if self.view is None:
            return None
        here = [c for c in self.view.cables if c.dst_port == pin
                and c.kind in ("route", "input")]
        if pin_kind(pin) == MOD:
            owner = self.table.owner(pin.partition(":")[2])
            mine = next((c for c in here if c.ref is owner), None)
            if mine is not None:
                return mine
        return here[0] if here else None

    def _picked(self, a: str, b: str) -> tuple[VCable | None, str]:
        picked = self._cable_at(a)
        if picked is not None:
            return picked, b
        return self._cable_at(b), a

    def _move_refusal(self, a: str, b: str) -> str | None:
        if is_output(a) and is_output(b):
            return SAME_SIDE
        picked, to = self._picked(a, b)
        if picked is None:
            return SAME_SIDE
        if picked.kind == "input":
            if pin_kind(to) != "in":
                return SAME_SIDE
            return self._value_refusal(f"out:{picked.addr}", to)
        if pin_kind(to) != MOD:
            return ROUTE_END
        p = self._param(to.partition(":")[2])
        if p is None:
            return NO_PARAM.format(pid=to.partition(":")[2])
        if p.id == picked.ref.target:
            return ALREADY
        why = meta_row_refusal(picked.ref, p.id)
        if why is not None:
            return why
        if not p.modulatable:
            return NOT_MODULATABLE.format(label=p.label or p.id)
        return None

    def move(self, a: str, b: str):
        """A cable's end picked up at input pin `a` and dropped on input pin
        `b` (or the reverse): a route re-pointed at another param
        (`move_route`, its depth subscribers with it; a taken param asks,
        and *Replace* is `replace_owner(row, target=…)`), or a modifier's
        input moved to another modifier's input."""
        why = self._move_refusal(a, b)
        if why is not None:
            return Refusal(why)
        picked, to = self._picked(a, b)
        if picked.kind == "input":
            m, k = picked.ref
            res = self.connect_value(f"out:{picked.addr}", to)
            if not isinstance(res, Refusal):
                self.set_input(m.id, k, "")
            return res
        row, pid = picked.ref, self._param(to.partition(":")[2]).id
        cur = self.table.owner(pid)
        if cur is not None and cur is not row:
            def replaced():
                gone = self.table.replace_owner(row, target=pid)
                learnmod.land_moved(row, row.source, self.reg.get(pid))
                return gone

            return Ask(cur, row, replaced, pid)
        return learnmod.move_route(self.table, self.reg, row, target=pid)

    # ---- a cable deleted ----

    def disconnect(self, cable: VCable):
        """Delete a cable: dispatched by kind (a render cable is N4's,
        `unwire`; a sequencer lane's binding is refused: it is rebound)."""
        if cable.kind == "render" or cable.type in RENDER_TYPES:
            return self._render("unwire", cable)
        if cable.kind == "lane":
            return Refusal(LANE_NO_DELETE)
        return self.disconnect_value(cable)

    def disconnect_value(self, cable: VCable):
        """A route → `remove` (its depth subscribers go with it); a desk
        row of the loaded patch → `remove`; a macro subscriber → out of
        its macro; a modifier's input → unset. The meta controller's rows (keys,
        the pad, an invariant or global-layer desk row) are `meta.desk`'s
        and are refused: ROUTING edits them."""
        table = self.table
        if cable.kind == "route":
            return table.remove(cable.ref)
        if cable.kind == "setter":
            b = cable.ref
            if is_meta_row(b):
                return Refusal(META_ROW.format(what=b.source))
            table.remove(b)
            table.redraw_serial += 1
            return None
        if cable.kind == "sub":
            mid, s = cable.ref
            m = table.macros.get(mid)
            if m is None:
                return Refusal(NOT_A_PORT)
            m.subs = [x for x in m.subs if x is not s]
            table.macros_serial += 1
            return None
        if cable.kind == "input":
            m, k = cable.ref
            return self.set_input(m.id, k, "")
        return Refusal(NOT_A_PORT)

    # ---- what an edit would do, nothing changed ----

    def connect_asks(self, src_port: str, dst_port: str) -> bool:
        """Would `connect` ask (a taken param's Replace / Keep, a pair's
        overlap) rather than land? Asked once `refusal` is None; when it is
        True, `connect` changes nothing and returns the question (an `Ask`
        or a `PairAsk`)."""
        if self.is_render(src_port, dst_port) or self.table is None:
            return False
        if self._binding(*self.ordered(src_port, dst_port)) is not None:
            return False
        if is_output(src_port) == is_output(dst_port):
            picked, to = self._picked(src_port, dst_port)
            if picked is None or picked.kind != "route":
                return False
            cur = self.table.owner(to.partition(":")[2])
            return cur is not None and cur is not picked.ref
        src, dst = self.ordered(src_port, dst_port)
        if pin_kind(dst) != MOD or pin_kind(src) == "bus":
            return False
        p = self._param(dst.partition(":")[2])
        addr = self.address(src)
        if p is None or addr is None:
            return False
        if _scheme(addr) == PAIR_SCHEME and (p.kind is not Kind.CONTINUOUS or p.integer):
            if p.kind in (Kind.TOGGLE, Kind.TRIGGER) or learnmod.file_refusal(self.table):
                return False
            return bool(learnmod.pole_rows(self.table, Binding(addr, p.id, "step", 1.0)))
        b = self.route_for(src, p)
        if self.table.refusal(b) is not None:
            return False
        if learnmod.pole_rows(self.table, b):
            return True
        cur = self.table.owner(p.id)
        return b.is_performer and cur is not None

    def disconnect_refusal(self, cable: VCable) -> str | None:
        """Why `disconnect` would refuse value cable `cable`, changing
        nothing; None when it would take it out. A render cable's is the
        render edit's own (`unwire`, asked with `dry`)."""
        if cable.kind == "lane":
            return LANE_NO_DELETE
        if cable.kind == "setter":
            return META_ROW.format(what=cable.ref.source) if is_meta_row(cable.ref) else None
        if cable.kind == "sub":
            return None if self.table.macros.get(cable.ref[0]) is not None else NOT_A_PORT
        return None if cable.kind in ("route", "input") else NOT_A_PORT

    def insert_refusal(self, cable: VCable, kind: str) -> str | None:
        """Why `insert_modifier` would refuse `kind` (a new modifier's kind,
        or a modifier's id) into `cable`, changing nothing; else None."""
        if cable.kind not in ("route", "input") or not cable.addr:
            return MOD_ONLY_ROUTE
        if kind in modmod.KINDS:
            return None
        m = self.table.modifier(kind)
        if m is None:
            return NO_SUCH_MOD.format(kind=kind)
        if m.address == cable.addr or (cable.kind == "input" and cable.ref[0].id == m.id):
            return SELF_LOOP
        return None

    # ---- nodes ----

    def add_modifier(self, kind: str, inputs: Iterable[str] = ()):
        """A new modifier node (`Bindings.add_modifier`, its params declared)."""
        if kind not in modmod.KINDS:
            return Refusal(NO_SUCH_MOD.format(kind=kind))
        return self.table.add_modifier(kind, tuple(inputs), self.reg)

    def insert_modifier(self, cable: VCable, kind: str):
        """A modifier dropped onto a cable: `kind` makes a new one, a
        modifier's id (``mod.3``) uses that one. The cable's source becomes
        its (first) input and its lane the cable's new source — a route's
        through `move_route` (op, depth and depth subscribers kept; a push
        keeps the rest its old source had, so a centred hand stays centred
        through a smooth), a modifier's input through `set_input`."""
        if cable.kind not in ("route", "input") or not cable.addr:
            return Refusal(MOD_ONLY_ROUTE)
        src = cable.addr
        table = self.table
        if kind in modmod.KINDS:
            m = table.add_modifier(kind, (src,), self.reg)
        else:
            m = table.modifier(kind)
            if m is None:
                return Refusal(NO_SUCH_MOD.format(kind=kind))
            if m.address == src or (cable.kind == "input" and cable.ref[0].id == m.id):
                return Refusal(SELF_LOOP)
            self.set_input(m.id, 0, src)
            m = table.modifier(kind)
        if cable.kind == "input":
            owner, k = cable.ref
            self.set_input(owner.id, k, m.address)
            return m
        b = cable.ref
        if b.op == "push" and b.rest is None and self.router is not None:
            b.rest = self.router.rest_of(src)
        learnmod.move_route(table, self.reg, b, source=m.address)
        return m

    def show_macro(self, mid: str):
        """An idle macro picked on the canvas: it gets a label ("macro 3"),
        so ROUTING's macro strip and the canvas both name it as in use."""
        if not is_macro(mid) or mid not in self.reg:
            return Refusal(NO_PARAM.format(pid=mid))
        m = self.table.macros.setdefault(mid, Macro())
        if not m.label:
            m.label = f"macro {mid.rpartition('.')[2]}"
        self.table.macros_serial += 1
        return m

    def remove_node(self, nid: str):
        """Delete a node: a modifier (`remove_modifier`: its params go,
        what fed it wired on to whatever read it); a macro (its label and every
        subscriber go — the knob stays: the eight are the meta controller's); a render
        node is N4's (`remove_render_node`); anything else is the meta controller's (a
        device, the analyzer, an LFO, a group) and is refused."""
        node = self.view.node(nid) if self.view is not None else None
        if node is not None:
            kind = node.kind
        else:
            kind = ("modifier" if modmod.number(nid) else "macro" if is_macro(nid)
                    else "render" if nid.startswith("render:")
                    else nid.partition(".")[0] if voice_of(nid) else "")
        if kind in FRAME_VKINDS:
            return self._render("remove_render_node", nid)
        if kind in BANK_SCHEMES:
            return self.remove_voice(nid, node)
        return self.remove_value_node(nid, kind, node)

    # ---- a bank's voices ----

    def remove_voice(self, nid: str, node: VNode | None = None):
        """Delete an LFO or an extra envelope (``lfo.3``, ``env.7``) through
        its bank (`Bank.remove`): its params go, the ids above keep theirs,
        a route on its lane goes dormant. A lane envelope (1–5) is refused.
        None when it went."""
        hit = voice_of(nid)
        label = node.label if node is not None else nid
        if hit is None:
            return Refusal(NOT_REMOVABLE.format(label=label))
        scheme, n = hit
        if scheme == envmod.GROUP and n in LANE_ENVS:
            return Refusal(LANE_ENV_KEPT.format(label=label))
        bank = bank_of(self.router, scheme)
        if bank is None:
            return Refusal(NO_BANK.format(what=BANK_WORDS[scheme][0]))
        if not bank.remove(n):
            return Refusal(NOT_REMOVABLE.format(label=label))
        return None

    def voice_refusal(self, scheme: str) -> str | None:
        """Why `add_voice` would refuse a voice of `scheme` (no such bank,
        the bank at its cap), changing nothing; else None."""
        if scheme not in BANK_SCHEMES:
            return NOT_A_PORT
        bank = bank_of(self.router, scheme)
        if bank is None:
            return NO_BANK.format(what=BANK_WORDS[scheme][0])
        return bank_refusal(bank, scheme)

    def add_voice(self, scheme: str):
        """A new LFO or envelope (`Bank.add`, one past the highest id, its
        params declared): its node id (``lfo.5``), or a Refusal at the cap."""
        why = self.voice_refusal(scheme)
        if why is not None:
            return Refusal(why)
        return f"{scheme}.{bank_of(self.router, scheme).add()}"

    def remove_value_node(self, nid: str, kind: str, node: VNode | None = None):
        if kind == "modifier" and self.table.modifier(nid) is not None:
            return self.table.remove_modifier(nid, self.reg)
        if kind == "macro" and nid in self.table.macros:
            return self.table.set_macros(
                {k: v for k, v in self.table.macros_doc().items() if k != nid}, self.reg)
        return Refusal(NOT_REMOVABLE.format(label=node.label if node is not None else nid))

    # ---- groups — a fold of the canvas and a list in
    # the loadable patch (`self.loaded_patch.groups`, its `layout`), each verb one undo
    # step: `push(label)` (the page's `undo.push(label, load=True)`: the
    # library's marks carry the groups and the layout) before the first
    # write. Returns a refusal in words, or None (its words in `said`) ----

    def _groups(self) -> list[dict] | None:
        pre = getattr(self, "loaded_patch", None)
        if pre is None:
            return None
        if getattr(pre, "groups", None) is None:
            pre.groups = []
        return pre.groups

    def _group(self, gid: str) -> dict | None:
        return next((g for g in self._groups() or () if g.get("id") == gid), None)

    def _step(self, label: str) -> None:
        if self.push is not None:
            self.push(label)

    def land_group(self, entry: Mapping) -> dict:
        """Add group `entry` (``{"name"?, "patch"?, "nodes", "open"?}`` — a
        `patches.Landing.group`, or Group's own) to the loadable patch as
        ``group.<n>``, n one past the loadable patch's `group_high` — the highest
        number it has ever held (the file's highest at the load,
        raised by every list assigned, carried by the marks), bumped here,
        so an ungrouped or undone group's number is never handed out again
        while the loadable patch is loaded. A bare `presets` with no floor yet (a
        test's) is seeded from the highest held. Named "group <n>" when it
        has no name; folded unless it says open. Pushes no undo step: the
        caller's verb has (Group's below; a spawn, whose landing
        is one step). Returns the entry as landed."""
        groups = self._groups()
        if groups is None:
            raise ValueError(NO_LOADABLE_GROUPS)
        high = getattr(self.loaded_patch, "group_high", None)
        if high is None:
            high = max((group_number(g.get("id")) for g in groups), default=0)
        n = int(high) + 1
        self.loaded_patch.group_high = n
        g = {"id": f"group.{n}", "name": str(entry.get("name") or f"group {n}")}
        if entry.get("patch"):
            g["patch"] = str(entry["patch"])
        g["nodes"] = list(dict.fromkeys(entry.get("nodes") or ()))
        if entry.get("devices"):
            g["devices"] = list(dict.fromkeys(entry["devices"]))
        g["open"] = bool(entry.get("open"))
        if entry.get("kept_by_host"):
            g["kept_by_host"] = list(entry["kept_by_host"])
        groups.append(g)
        return g

    def group(self, ids: Iterable[str], name: str | None = None
              ) -> tuple[dict | None, list[str]]:
        """Group (right-click with nodes selected): of canvas ids `ids`, the
        ones a group may hold (`patches.groupable`: any node the
        loadable patch saves — whether it saves as a patch is asked at the save) made
        one group, folded, named "group <n>" — one undo step. Returns (the
        entry, or None when nothing was grouped; the words for what was
        left out: "output.all is the meta controller's window; left out", a node another group
        held moved here, said; "nothing to group"). A node is in one group
        at most: grouping a member of another moves it (an emptied group
        goes); a group holds nodes, never a group."""
        groups = self._groups()
        if groups is None:
            return None, [NO_LOADABLE_GROUPS]
        ids = list(dict.fromkeys(ids))
        mem, refused = patches.groupable(getattr(self.graph, "spec", None), self.table, ids)
        ok = set(mem.canvas())
        keep = [cid for cid in ids if cid in ok]
        if not keep:
            return None, [*refused, NOTHING_TO_GROUP]
        self._step(f"group {len(keep)} nodes")
        said = list(refused)
        for g in list(groups):
            gone = [cid for cid in g["nodes"] if cid in keep]
            if not gone:
                continue
            said += [GROUP_MOVED.format(node=cid.removeprefix("render:"), other=g["name"])
                     for cid in gone]
            _drop_members(groups, g, set(keep))
        entry = self.land_group({"name": name, "nodes": keep})
        self.said = GROUPED.format(n=len(keep), s="" if len(keep) == 1 else "s",
                                   name=entry["name"])
        return entry, said

    def ungroup(self, gid: str) -> str | None:
        """Ungroup: the entry taken out of the list, nothing else — every
        node, cable and position stays. One undo step."""
        g = self._group(gid)
        if g is None:
            return NO_GROUP.format(gid=gid)
        self._step(f"ungroup {g['name']}")
        self._groups().remove(g)
        k = len(g["nodes"])
        self.said = UNGROUPED.format(name=g["name"], n=k, s="" if k == 1 else "s")
        return None

    def delete_group(self, gid: str) -> str | None:
        """Delete a group: every member node deleted as `remove_node` deletes
        one — a picture node's chain closed over it, a modifier's feed wired
        on — and the entry with them, as **one** undo step. Members go in the
        group's order, so a chain inside it closes over each in turn. A member
        that may not go (a lane envelope, the camera) stays, in the group, said;
        the group goes only when none stays. Devices a group holds are not the
        patch's and stay."""
        slug = meta_group_patch(gid)
        if slug is not None:
            return self._delete_meta_group(gid, slug)
        g = self._group(gid)
        if g is None:
            return NO_GROUP.format(gid=gid)
        total = len(g["nodes"])
        kept: list[str] = []
        why: list[str] = []
        self._step(f"delete {g['name']}")
        push, self.push = self.push, None       # (the one step above is the verb's)
        try:
            for cid in list(g["nodes"]):
                refused = (removal_refusal(self, cid) if self.dry and value_node(cid)
                           else self._remove_member(cid))
                if refused:
                    kept.append(cid)
                    why.append(str(refused))
        finally:
            self.push = push
        groups = self._groups() or []
        # (a landing takes a deleted member off its group, and an emptied group
        # off the list: `LoadedPatch.settle_groups`; a dry run's copy is left as it is)
        held = any(x is g for x in groups)
        if kept:
            g["nodes"] = kept
            self.said = GROUP_PART_KEPT.format(name=g["name"], n=len(kept), why="; ".join(why))
            return None
        if held:
            groups.remove(g)
        self.said = GROUP_DELETED.format(name=g["name"], n=total, s="" if total == 1 else "s")
        gone = self._meta_members_leave(g)
        if gone:
            self.said += f"; {', '.join(gone)} left the meta controller"
        return None

    def _meta_members_leave(self, g: dict) -> list[str]:
        """Group `g`'s meta members out of the meta controller (`groupmeta.remove`),
        a step on the meta controller's stack that is one with the deck's
        (`undo.link_newest`); the ids that left. A dry run takes none."""
        lib = getattr(self.loaded_patch, "lib", None)
        meta = getattr(lib, "meta_state", None)
        patch = g.get("patch")
        if self.dry or meta is None or patch not in getattr(meta, "meta_groups", {}):
            return []
        undo.push_meta(f"delete {g['name']}'s analyzers", load=True)
        undo.link_newest(undo.watching(self.reg), undo.meta_stack())
        return groupmeta.remove(lib, patch)

    def _meta_held(self, slug: str) -> tuple[Any, dict | None]:
        """(the library, the meta controller's group of patch `slug`, or None)."""
        lib = getattr(self.loaded_patch, "lib", None)
        groups = getattr(getattr(lib, "meta_state", None), "meta_groups", None) or {}
        return lib, groups.get(slug)

    def _look_of(self, slug: str) -> dict | None:
        """The loaded patch's group spawned from, or saved as, patch `slug`."""
        return next((g for g in self._groups() or () if g.get("patch") == slug), None)

    def _delete_meta_group(self, gid: str, slug: str) -> str | None:
        """Delete the meta controller's group of patch `slug`: with the loaded
        patch's group of that patch, the two as one (`delete_group` on it); else
        its members out of the meta controller, one step on its stack."""
        lib, held = self._meta_held(slug)
        if held is None:
            return NO_GROUP.format(gid=gid)
        look = self._look_of(slug)
        if look is not None:
            return self.delete_group(look["id"])
        if self.dry:
            return None
        name = str(held.get("name") or slug)
        undo.push_meta(f"delete {name}", load=True)
        gone = groupmeta.remove(lib, slug)
        self.said = META_GROUP_DELETED.format(name=name, ids=", ".join(gone) or "nothing")
        return None

    def _update_meta_group(self, gid: str, slug: str, note: str) -> str | None:
        """**Update patch** on the meta controller's group of patch `slug`: with the
        loaded patch's group of that patch, the two written as one (`save_patch` on
        it); else the file's ``analyzers`` rewritten as the members run now, the rest
        of it as it is. `note` "" keeps the file's note."""
        lib, held = self._meta_held(slug)
        if held is None:
            return NO_GROUP.format(gid=gid)
        path = lib.path_of("patches", slug) if lib is not None else None   # (library.PATCHES)
        try:
            doc = json.loads(path.read_text()) if path is not None else None
        except (OSError, ValueError):
            doc = None
        if not isinstance(doc, dict):
            return META_GROUP_FILE_GONE.format(patch=slug)
        note = str(note or "").strip() or str(doc.get("note") or "")
        look = self._look_of(slug)
        if look is not None:
            return self.save_patch(look["id"], str(doc.get("name") or slug), note)
        doc[patches.ANALYZERS] = groupmeta.members_doc(lib, slug)
        doc["note"] = note
        if self.dry:
            try:
                lib.writable()
            except Exception as e:  # noqa: BLE001 — LibraryError: said, nothing landed
                return str(e)
            return None
        try:
            lib.save_patch(doc)
        except Exception as e:  # noqa: BLE001 — LibraryError, OSError: said, nothing landed
            return str(e)
        self.said = UPDATED_PATCH.format(name=doc.get("name") or slug)
        return None

    def _remove_member(self, cid: str) -> str | None:
        """Group member `cid` deleted (`remove_node`, as its own verb): the
        refusal in words, or None."""
        got = self.remove_node(cid)
        return str(got) if isinstance(got, Refusal) else None

    def rename_group(self, gid: str, name: str) -> str | None:
        """Rename… (the side pane's name, Enter): one undo step; an empty
        name is refused, the same name does nothing."""
        g = self._group(gid)
        if g is None:
            return NO_GROUP.format(gid=gid)
        name = str(name).strip()
        if not name:
            return GROUP_NEEDS_NAME
        if name == g["name"]:
            return None
        self._step(f"rename {g['name']} to {name}")
        g["name"] = name
        self.said = f"renamed to {name}"
        return None

    def set_open(self, gid: str, on: bool) -> str | None:
        """Open (`+`) or Fold (`-`): the entry's `open`, saved with the
        loadable patch (D4: "saved, folded until +"), so one undo step and the
        loadable patch dirty."""
        g = self._group(gid)
        if g is None:
            return NO_GROUP.format(gid=gid)
        if bool(g.get("open")) == bool(on):
            return None
        self._step(f"{'open' if on else 'fold'} {g['name']}")
        g["open"] = bool(on)
        return None

    def leave_group(self, gid: str, nid: str) -> str | None:
        """A member dragged out of its region (**ungroup one**): its id taken
        from the list, one undo step; the last member leaving takes the group
        with it, said. Where it went is the panel's own layout."""
        return self.leave_groups([(gid, nid)])

    def leave_groups(self, moves: Iterable[tuple[str, str]]) -> str | None:
        """Several members dragged out of their regions at once — each
        ``(group id, node id)`` — as **one** undo step (one gesture, one ⌘Z):
        each id taken from its list; a group its last member leaves goes, said."""
        todo: list[tuple[dict, str]] = []
        for gid, nid in moves:
            g = self._group(gid)
            if g is None:
                return NO_GROUP.format(gid=gid)
            if nid in g["nodes"] and not any(t[1] == nid for t in todo):
                todo.append((g, nid))
        if not todo:
            return None
        hit = list({id(g): g for g, _ in todo}.values())
        self._step(f"{todo[0][1]} leaves {hit[0]['name']}" if len(todo) == 1 else
                   f"{len(todo)} nodes leave {', '.join(g['name'] for g in hit)}")
        said = []
        for g in hit:
            nids = [nid for gg, nid in todo if gg is g]
            node = ", ".join(nid.removeprefix("render:") for nid in nids)
            if _drop_members(self._groups(), g, set(nids)):
                said.append(LEFT_EMPTY.format(node=node, name=g["name"]))
            else:
                said.append(LEFT_GROUP.format(node=node, name=g["name"]))
        self.said = "; ".join(said)
        return None

    # ---- patches — a spawn is a fragment of a
    # loadable patch load through today's doors, in load order, one undo step:
    # `push(label)` once, before the first write, and nothing else pushes
    # (`_land` is run with the push held). Each returns a refusal in words,
    # nothing changed, or None (its words in `said`) ----

    def _spawn_refusal(self, landing) -> str | None:
        """Whether `landing` (a `patches.Landing` read off the loadable patch as it
        stood) still lands as it says: its render names free, its modifier
        ids the next ones, its voices free in banks there are — else the
        words (the loadable patch moved under the sheet; nothing is written)."""
        if self.graph is None or self.loaded_patch is None or self.table is None:
            return NO_LOADABLE_SPAWN
        # a scene the host already has …; `getattr`: a sheet held
        # open across a hot reload holds a `Landing` of the class before it
        why = getattr(landing, "refusal", None)
        if why is not None:
            return why
        name = landing.group.get("name") or "the patch"
        have = patches.spec_names(getattr(self.graph, "spec", None))
        if any(c.startswith("render:") and c[7:] in have for c in landing.group.get("nodes", ())):
            return SPAWN_STALE.format(name=name)
        held = {m.id for m in getattr(self.table, "modifiers", ())}
        if any(d.get("id") in held for d in landing.modifiers):
            return SPAWN_STALE.format(name=name)
        for scheme, ids in (("lfo", landing.lfos), ("env", landing.envs)):
            if not ids:
                continue
            bank = bank_of(self.router, scheme)
            if bank is None:
                return NO_BANK.format(what=BANK_WORDS[scheme][0])
            if any(n in bank for n in ids):
                return SPAWN_STALE.format(name=name)
        return None

    def _land_quiet(self, doc: dict, label: str, said: str) -> str | None:
        """`_land` with no undo step of its own (the verb pushed one)."""
        push, self.push = self.push, None
        try:
            return _land(self, doc, label, said)
        finally:
            self.push = push

    def spawn(self, landing, choices: Mapping[int, str] | None = None,
              splice=None) -> str | None:
        """Land `landing` (`patches.spawn`'s) as **one undo
        step**, through the doors a loadable patch load uses, in its order:

        1. the section re-read with the patch's nodes and its own wires (and,
           with `splice` — a picture cable `a → b.port` — the cable taken out
           and `a → <inlet>`, `<outlet> → b.port` put in, `render_insert`'s
           shape) and landed (`gs.land`), so its params exist;
        2. its voices (`bank.add(n)`), its modifiers (`add_modifier`), its
           values (`lib.restore`);
        3. each route (`Bindings.add`; where the sheet answered the patch,
           `replace_owner` — a one-owner source's other rows let go first,
           one axis one param — and where it answered the loadable patch, nothing:
           the row kept in the group's `kept_by_host`, said), each desk row
           (`bind(write=False)`, the same choice), the subscribers
           (`set_macros`, merged);
        4. the group (`land_group`, its open ports and rename map kept on
           the live entry for the meta controller — never saved) and its layout at
           the drop point; the desk redrawn.

        `choices`: conflict index → ``"patch"`` or ``"preset"`` (a row
        not answered is the patch's). Nothing is attached by itself:
        with no `splice` every host port is an open pin. No file is written.
        Under `dry` (the edit's) it only says whether it would land."""
        why = self._spawn_refusal(landing)
        if why is not None:
            return why
        name = landing.group.get("name") or "patch"
        doc = _doc(self)
        doc["nodes"] = [*doc.get("nodes", []), *copy.deepcopy(list(landing.nodes))]
        doc["wires"] = [*doc.get("wires", []), *copy.deepcopy(list(landing.wires))]
        # the patch's keyed members join the host's
        keyed = set(doc.get(rgraph.KEYS_KEY, ())) | set(getattr(landing, "keys", ()))
        if keyed:
            doc[rgraph.KEYS_KEY] = sorted(keyed)
        else:
            doc.pop(rgraph.KEYS_KEY, None)
        ends = None
        if splice is not None:
            s, d, why = _cable_ends(self, splice)
            if why is not None:
                return why
            why = splice_refusal(name, landing.ports, IMAGE)
            if why is not None:
                return why
            ins, outs = patch_pins(landing.ports)
            ends = (s, d, ins[0]["to"], outs[0]["from"])
            _splice(doc, *ends)
        label = (f"spawn {name}" if ends is None
                 else f"splice {name} into {ends[0]} → {ends[1]}")
        why = _land(self, doc, label, "", dry=True)
        if why is not None or self.dry:
            return why
        self._step(label)
        why = self._land_quiet(doc, label, "")
        if why is not None:
            # unreachable in practice: the dry run read this same doc (already
            # normalised by it) over the same files and said it lands. Were it
            # reached, nothing has been written yet, so the step just pushed
            # closes with nothing to put back and `Undo._close` takes it off
            # the stack (tests/graph/test_editor_groups.py proves it)
            return why
        table, reg = self.table, self.reg
        notes = list(landing.notes)
        for scheme, ids in (("lfo", landing.lfos), ("env", landing.envs)):
            bank = bank_of(self.router, scheme)
            for n in ids:
                bank.add(n)
        for d in landing.modifiers:
            m = modmod.Modifier.from_json(dict(d))
            got = table.add_modifier(m.kind, m.inputs, reg, **m.params)
            if got is None or got.id != m.id:          # (the refusal above rules it out)
                notes.append(f"{m.id} landed as {getattr(got, 'id', '?')}")
        lib = getattr(self.loaded_patch, "lib", None)
        values = landing.values
        if values and lib is not None:
            missing = lib.restore(values)
            if missing:
                notes.append(f"{len(missing)} value(s) for no param: " + ", ".join(missing[:4]))
        media = getattr(reg, "media", None)
        for c, sids in getattr(landing, "bins", {}).items():
            if media is not None and c in media.channels:     # (each member channel's bin,
                bin_ = media.channels[c].bin                  # as saved: no shared twin
                for i, sid in enumerate(sids[:len(bin_)]):    # put for a local id)
                    bin_[i] = sid
        kept = self._spawn_rows(landing, choices or {}, notes)
        if landing.macros:
            notes += table.set_macros({**table.macros_doc(), **copy.deepcopy(landing.macros)},
                                      reg)
        lay = getattr(self.loaded_patch, "layout", None)
        if lay is None:
            lay = self.loaded_patch.layout = {}
        for cid, xy in landing.layout.items():
            lay[cid] = [round(float(xy[0])), round(float(xy[1]))]
        entry = self.land_group({**landing.group, "kept_by_host": kept})
        if ends is None and landing.ports:
            entry["ports"] = copy.deepcopy([dict(p) for p in landing.ports])
        if landing.renames:
            entry["renames"] = dict(landing.renames)
        table.redraw_serial = getattr(table, "redraw_serial", 0) + 1
        self.spawned = entry
        k = len(landing.group.get("nodes", ()))
        said = (SPLICED.format(name=entry["name"], s=ends[0], d=ends[1]) if ends is not None
                else SPAWNED.format(name=entry["name"], n=k, s="" if k == 1 else "s"))
        if kept:
            said += " · " + KEPT_SAID.format(n=len(kept), s="" if len(kept) == 1 else "s")
        self.said = "; ".join([said, *notes])
        return None

    def _spawn_rows(self, landing, choices: Mapping[int, str], notes: list[str]) -> list[dict]:
        """`spawn`'s step 3: the routes and the desk rows through the
        table's doors, each conflict as the sheet answered it. Returns the
        rows kept for the loadable patch (`kept_by_host`: the row as the patch had
        it, renamed, and the control in `words`)."""
        table = self.table
        conflicts = list(landing.conflicts)
        glyph = getattr(self.profile, "glyph", None)

        def answer(row: Mapping, kinds: tuple[str, ...]):
            for k, c in enumerate(conflicts):
                if c.kind in kinds and c.row == dict(row):
                    return c, choices.get(k, PATCH_SIDE)
            return None, None

        def keep(c) -> dict:
            words = row_words(str(c.row.get("source", c.control_or_source)),
                              glyph if Binding(str(c.row.get("source", "")), "").is_midi
                              else None)
            return {**copy.deepcopy(c.row), "words": words}

        kept: list[dict] = []
        for r in landing.routes:
            b = Binding.from_json(dict(r))
            c, which = answer(r, ("source", "target"))
            if which == LOADABLE_SIDE:
                kept.append(keep(c))
                continue
            try:
                if c is None:
                    table.add(b)
                    continue
                if c.kind == "source":      # one axis, one param (`Learn._place`)
                    why = table.refusal(b)  # asked first: the host's rows go only
                    if why is not None:     # once the patch's is sure to land
                        raise ValueError(why)
                    for x in [x for x in table.routes()
                              if x.source == b.source and x.target != b.target]:
                        table.remove(x)
                table.replace_owner(b)
            except Owned as e:              # (a performer the Landing did not see)
                kept.append({**copy.deepcopy(dict(r)), "words": row_words(b.source)})
                notes.append(str(e))
            except ValueError as e:
                notes.append(f"{b.source} → {b.target}: {e}")
        for r in landing.desk:
            b = Binding.from_json({**dict(r), "layer": "preset"})
            c, which = answer(r, ("desk",))
            if which == LOADABLE_SIDE:
                kept.append(keep(c))
                continue
            try:
                table.bind(b, write=False)
            except ValueError as e:
                notes.append(f"{b.source} → {b.target}: {e}")
        return kept

    def splice(self, landing, cable, choices: Mapping[int, str] | None = None) -> str | None:
        """A patch dropped on picture cable `cable`: `spawn`
        with the cable taken out and the patch's one inlet and one outlet
        wired either side of it, in the same undo step."""
        return self.spawn(landing, choices, splice=cable)

    def wire_as_saved(self, gid: str) -> str | None:
        """**wire as saved**: each open pin of group `gid`
        whose `was` names a node the loadable patch has, with that port free, wired
        as the patch was saved — an inlet `was → <member port>`, an outlet
        `<member> → was` — all in **one undo step**; every other pin
        refused in words ("output.all.image is taken", "no node
        tripcolour"). Never takes a port over (`wire_taking_over` is the
        chip that does). Returns the refusals joined (None: every pin
        wired); what landed is `said`."""
        g = self._group(gid)
        if g is None:
            return NO_GROUP.format(gid=gid)
        ports = open_ports(getattr(self.graph, "spec", None), g)
        if not ports:
            return NOTHING_OPEN.format(name=g["name"])
        doc, wired, _, refused = self._saved_pins(ports)
        why = "; ".join(refused) if refused else None
        if not wired:
            return why
        label = f"wire {g['name']} as saved"
        self._step(label)
        landed = self._land_quiet(doc, label, WIRED_AS_SAVED.format(wires=", ".join(wired)))
        return landed or why

    def take_over_of(self, gid: str) -> TakeOver | None:
        """What the take-over chip of group `gid` would do, or None when it
        has nothing to do: no pin of the group is refused for a taken port
        that a press could take. Reads only."""
        got = self._take_over(gid)
        return got[0] if got is not None else None

    def wire_taking_over(self, asked: TakeOver) -> str | None:
        """The take-over chip: what
        **wire as saved** does, and each outlet's taken port is cut for it,
        every cut named on the chip, all of it **one undo step**, the cut said
        after. The source of a cut cable stays on the canvas, unwired
        (`_keep_declared`), and nothing re-wires it: the graph stays WYSIWYG.
        `asked` is what the chip said when the mouse went down: a section, a
        group or a plan that has moved since refuses in words, nothing cut (a
        bank press may load another loadable patch under a held chip). A pin refused
        for another reason stays refused, returned joined as ever."""
        got = self._take_over(asked.gid)
        if (got is None or asked.spec is not got[0].spec or asked.cuts != got[0].cuts
                or asked.wires != got[0].wires):
            return TAKE_OVER_STALE.format(name=asked.name)
        plan, doc = got
        cuts = ", ".join(plan.words)
        label = TAKE_OVER_UNDO.format(name=plan.name, cuts=cuts)
        self._step(label)
        said = "; ".join((WIRED_AS_SAVED.format(wires=", ".join(plan.wires)),
                          CUT_SAID.format(cuts=cuts)))
        landed = self._land_quiet(doc, label, said)
        return landed or ("; ".join(plan.refused) if plan.refused else None)

    def _take_over(self, gid: str) -> tuple[TakeOver, dict] | None:
        """(the plan, the section it lands), or None: nothing to take over."""
        g = self._group(gid)
        spec = getattr(self.graph, "spec", None)
        ports = open_ports(spec, g) if g is not None else []
        if not ports:
            return None
        doc, wired, cuts, refused = self._saved_pins(ports, take_over=True)
        if not cuts:
            return None
        slots = getattr(self, "slots", ())
        plan = TakeOver(gid=gid, name=g["name"], spec=spec,
                        cuts=tuple((x["from"], x["to"]) for x in cuts),
                        words=tuple(f"{source_said(x['from'], slots)} → {port_said(x['to'], slots)}"
                                    for x in cuts),
                        wires=tuple(wired), refused=tuple(refused))
        return plan, doc

    def _saved_pins(self, ports: list[dict], take_over: bool = False
                    ) -> tuple[dict, list[str], list[dict], list[str]]:
        """`ports` as a press would land them on the section as it stands:
        (the section after, the wires landed in words, the wires cut, the
        refusals). A port taken is refused, or with `take_over` an outlet's
        taken port gives up what feeds it. `scene.geometry` takes many, so
        nothing is cut for it. An inlet's port is the patch's own: one with a
        wire in it is no open pin (`open_ports`), so a hand's wire is not cut."""
        spec = getattr(self.graph, "spec", None)
        doc = _doc(self)
        have = set(frame_names(spec))
        into = {x["to"] for x in doc.get("wires", [])}
        landed: set[str] = set()    # (a port this press wired is not the host's to give up)
        refused, wired, cuts = [], [], []
        for p in ports:
            was = p.get("was")
            if not isinstance(was, str) or not was:
                refused.append(NO_WAS.format(port=p.get("id")))
                continue
            taking = False
            if "to" in p:
                node = canvas_node(was)
                w = {"from": was, "to": p["to"]}
            else:
                node = canvas_node(was.rpartition(".")[0])
                w = {"from": p["from"], "to": was}
                if was in into and not rgraph.is_many_port(was):
                    if not take_over or was in landed:
                        refused.append(PORT_TAKEN.format(port=was))
                        continue
                    taking = True
            if isinstance(p.get(rgraph.WIRE_DEPTH), (int, float)):   # an inlet's
                w[rgraph.WIRE_DEPTH] = p[rgraph.WIRE_DEPTH]          # or an outlet's depth
            if node not in have and kind_of(node) not in ALWAYS_KINDS:
                refused.append(NO_HOST_NODE.format(name=node))
                continue
            trial = copy.deepcopy(doc)
            gone = [x for x in trial.get("wires", []) if x["to"] == was] if taking else []
            trial["wires"] = _wire_placed([x for x in trial.get("wires", []) if x not in gone],
                                          w, p.get("before"))
            # (a node a cut was the last mention of stays drawn, faint)
            _keep_declared(trial, [x["from"] for x in gone])
            why = _land(self, trial, "", "", dry=True)
            if why is not None:
                refused.append(f"{w['from']} → {w['to']}: {why}")
                continue
            doc = trial
            into.add(w["to"])
            landed.add(w["to"])
            cuts += gone
            wired.append(f"{w['from']} → {w['to']}")
        return doc, wired, cuts, refused

    def _group_devices(self, g: dict, lib, skip=frozenset()) -> tuple[list[dict], list[str]]:
        """Group `g`'s device members as full entries for its patch, and the
        roles found nowhere: each from the device set's entries as they stand
        (`device_entries`: an `enabled = false` there is kept, so the device lands
        off where it is new), else from the patch the group came from."""
        roles = [r for r in g.get("devices") or () if r not in skip]
        if not roles:
            return [], []
        have = {str(e.get("role", "")): e for e in self.device_entries()}
        if lib is not None and g.get("patch") and any(r not in have for r in roles):
            try:
                saved = lib.read_patch(g["patch"]).get(patches.DEVICES) or ()
            except Exception:  # noqa: BLE001 — gone or unreadable: the device set's alone
                saved = ()
            for e in saved:
                have.setdefault(str(e.get("role", "")), e)
        out = [{k: v for k, v in have[r].items() if k != "enabled" or v is False}
               for r in roles if r in have]
        return out, [r for r in roles if r not in have]

    def save_patch(self, gid: str, name: str, note: str = "") -> str | None:
        """**Save as patch…** / **Update patch**: group
        `gid` cut out of the loaded patch (`patches.lift` over
        `LoadedPatch.parts()`), named, and written as ``<library>/patches/<slug>.json``
        (`Library.save_patch`: an older text of it to the trash) — that
        file and nothing else. A member the lift's rule refuses (a
        hand-edited file can hold one) refuses the save, in its words,
        nothing written; a host macro's subscriber left behind is said.
        The group's `patch` then names the slug: a loadable patch edit, one undo
        step, the dirty dot lit. With `dry`, asked whether it would land:
        nothing written."""
        slug = meta_group_patch(gid)
        if slug is not None:
            return self._update_meta_group(gid, slug, note)
        g = self._group(gid)
        if g is None:
            return NO_GROUP.format(gid=gid)
        name = str(name or "").strip()
        if not name:
            return PATCH_NEEDS_NAME
        stem = patches.slug(name)
        lib = getattr(self.loaded_patch, "lib", None)
        if (g.get("patch") != stem and lib is not None
                and lib.path_of("patches", stem) is not None):     # (library.PATCHES)
            # (review fix) another patch has this file: Save as never replaces it
            return PATCH_EXISTS.format(name=name)
        spec, table, values, layout = self.loaded_patch.parts()
        # a group holds any node the loadable patch saves; what a patch
        # cannot carry is asked here, at the save, and refused in words
        _, refused = patches.select(spec, table, g["nodes"])
        if refused:
            return SAVE_REFUSED.format(name=g["name"], why="; ".join(refused))
        media = getattr(self.loaded_patch, "media", None)
        bins = media.to_json()["channels"] if media is not None else None
        meta = getattr(lib, "meta_state", None)
        members = (groupmeta.members_doc(lib, g["patch"])
                   if meta is not None and g.get("patch") in getattr(meta, "meta_groups", {}) else {})
        devices, missing = self._group_devices(g, lib, skip=set(members))
        if missing:
            return SAVE_REFUSED.format(name=g["name"], why=DEVICES_GONE.format(
                roles=", ".join(missing)))
        doc, said = patches.lift(spec, table, values, layout, g["nodes"], bins)
        doc["name"], doc["note"] = name, str(note or "").strip()
        if devices:
            doc[patches.DEVICES] = devices
        if members:
            doc[patches.ANALYZERS] = members
        if self.dry:            # asked whether it would land: nothing written
            if lib is None:
                return PATCH_NO_LIBRARY
            try:
                lib.writable()
            except Exception as e:  # noqa: BLE001 — LibraryError: said, nothing landed
                return str(e)
            return None
        try:
            path = self.loaded_patch.lib.save_patch(doc)
        except Exception as e:  # noqa: BLE001 — LibraryError, OSError: said, nothing landed
            return str(e)
        stem = path.name[:-5]
        update = g.get("patch") == stem
        if g.get("patch") != stem:
            self._step(f"save {g['name']} as patch {name}")
            if members and meta is not None:     # its meta members are the new patch's now
                undo.push_meta(f"save {g['name']} as patch {name}", load=True)
                meta.meta_groups[stem] = {**meta.meta_groups.pop(g["patch"]), "patch": stem,
                                          "name": name}
            g["patch"] = stem
        self.said = "; ".join([(UPDATED_PATCH if update else SAVED_PATCH).format(name=name),
                               *said])
        return None


def _wire_placed(wires: list[dict], w: dict, before: Any) -> list[dict]:
    """`wires` with `w` added: just before the wire from `before` into its
    port (a many-wire port's order is the draw order, `patches.lift`), else
    last."""
    at = next((k for k, x in enumerate(wires)
               if x["to"] == w["to"] and x["from"] == before), len(wires))
    return [*wires[:at], w, *wires[at:]]






# ---------------------------------------------------------------- render edits
#
# The GRAPH page's edits of the render graph: a cable dragged between two
# picture ports, or geometry into `scene.geometry`, is a wire in the
# loadable patch's `graph` section (`graph.Wire`); the picker adds a node; deleting
# a render node or cable takes it out of the section. Each edit is a new
# section read back through `graph.read_graph` with the build's effect
# files — so a refusal is the very note a loadable patch file would get, in its
# words (the types, the loops: `wire_loops`, over the drawn wires),
# and nothing changes — then landed through the loadable patch's `GraphSection`
# (`land`: the instances' params declared or dropped, the renderer handed
# the new wiring, which builds the graph again), one undo step before it
# (`push`), the loadable patch dirty. The seam with the modulation edits
# is the port type: image / geometry / mask cables are these
# (`RENDER_TYPES`), value / trigger cables the modulation edits'.
#
# The section is a wired frame in the owner's ids, and the page
# edits it as it stands — every node and wire of it deletes. What stays
# refused: a type error, a loop, the meta controller's own —
# a window (delete takes its wires: `OUTPUT_UNWIRED`).


KNOB_DEPTH_STEPS = (1.0, 0.5, 0.25, 0.125)     # shares of a knob's range
SET_DEPTH_SAID = "{wire}: depth {depth:g}"


def depth_choices(w: rgraph.Wire) -> list[tuple[float, str]]:
    """The depths offered for field wire `w` into a knob — 1 (the
    field as it is, in the knob's units), then ±⅛ … ±1 of the knob's range
    (a field of 0 … 1 then sweeps that share of it) — each with its words;
    none for a wire into no knob."""
    if not rgraph.is_knob_port(w.node, rgraph.wire_node_kind(w.node), w.port):
        return []
    spec = rgraph.knob_spec(w.node)
    p = next((p for p in spec.params if p.key == w.port), None) if spec is not None else None
    if p is None:
        return []
    span = p.hi - p.lo
    out: list[tuple[float, str]] = [(1.0, "1: the field as it is")]
    for k in KNOB_DEPTH_STEPS:
        for sign in (1.0, -1.0):
            d = sign * span * k
            share = {1.0: "its whole range", 0.5: "half its range",
                     0.25: "a quarter of its range", 0.125: "an eighth of its range"}[k]
            out.append((d, f"{d:+g}: {'' if sign > 0 else 'minus '}{share}"))
    return out


def set_wire_depth(edit: Edit, w: rgraph.Wire, depth: float) -> str | None:
    """Field wire `w` into a knob at `depth` (`graph.WIRE_DEPTH`),
    one undo step; refused in words for a wire the section does not have."""
    doc = _doc(edit)
    wires = doc.get("wires", [])
    at = next((i for i, x in enumerate(wires) if (x.get("from"), x.get("to")) == (w.src, w.dst)),
              None)
    if at is None:
        return NO_SUCH_WIRE.format(wire=str(w))
    doc["wires"] = [*wires[:at], rgraph.Wire(w.src, w.dst, float(depth)).to_json(),
                    *wires[at + 1:]]
    said = SET_DEPTH_SAID.format(wire=w, depth=depth)
    return _land(edit, doc, f"depth {w.dst}", said)


def knob_pin(pin: str) -> str | None:
    """A knob's row on GRAPH — its `param:`, `base:`, `mod:` or
    `depth:` pin of an effect's `<effect>.<key>` — as the knob's field port,
    `rin:<effect>/<key>`, so a field cable dropped on the knob wires it (or
    is refused in words: a choice, a count, a rate); None for any other pin."""
    head, _, pid = pin.partition(":")
    name = rgraph.effect_owner(pid) if head in ("param", BASE, MOD, DEPTH) else None
    if name is None:
        return None
    key = pid[len(name) + 1:]
    takes = rgraph.effect_ports(name)[1]
    if (key in rgraph.PORT_NAMES or takes.get(key) != FIELD) and rgraph.knob_refusal(name, key) is None:
        return None
    return f"rin:{name}/{key}"


def spec_name(pin: str, render_graph=None) -> tuple[str | None, str | None]:
    """A canvas pin or node id (`rout:<node>`, `rin:<node>/<port>`,
    `render:<node>`), or a name as the loadable patch's graph says it → (that
    name — `hands.2`, `acid.2`, `output.2.image`, `scene.geometry` —,
    None), or (None, why it is no name a wire may use). The canvas's
    names are the section's, so a pin is its name.
    `render_graph` is unused: kept for the callers' signature."""
    head, _, rest = pin.partition(":")
    if head not in ("rout", "rin", "render") or not rest:
        node = pin if kind_of(pin) is not None else pin.rpartition(".")[0]
        return (pin, None) if kind_of(node) is not None else (None, f"no node {pin!r}")
    name, _, port = rest.partition("/")
    if head == "rout" and _bus_source(name):
        return name, None                    # All outputs' bus pin
    kind = kind_of(name)
    if kind is None:
        return None, f"no node {name!r}"
    if head == "rin":
        return f"{name}.{port}", None
    return name, None


# the picker's groups, by an item's kind, drawn in this order
# (ui_graph.render_picker; the starters first, in their own ▸)
PICKER_GROUP: dict[str, str] = {
    "starter": "starters",
    "scene": "scene", "shape": "scene", "hands": "scene", "guide": "scene",
    "cloud": "scene", "camera": "scene", INSTANCES_KIND: "scene",
    "pattern": "pictures", "composite": "pictures", "switch": "pictures",
    "channels": "pictures", "resize": "pictures", "delay": "pictures",
    # a new channel under media ▸ (the next free letter); the
    # segment there too (what a channel's picture is cut into), the mask
    # nodes in their own group, masks ▸
    "channel": "media", "segment": "media",
    "matte": "masks", "cut": "masks", "handmask": "masks", "bodymask": "masks",
    "effect": "effects",
    "slot": "slot on",
}
PICKER_GROUPS = tuple(dict.fromkeys(PICKER_GROUP.values()))
# the frame kinds an add numbers by the id rule, one past the highest the
# section names (by an entry or a wire)
NUMBERED_ADDS = (SHAPE_KIND, PATTERN_KIND)


def picker(edit: Edit) -> list[tuple[str, str | None, str]]:
    """The right-click picker's list: (kind, file, label), in
    the owner's groups (`PICKER_GROUP`) — starters ▸ (`STARTERS`: each
    item's file its key); scene ▸ (the
    scene, the shape, hands, a hands guide, a point cloud, a
    camera, an instancing node);
    pictures ▸ (the faces pattern, a composite, a switch,
    a switch over the channels, resize and delay); media ▸
    (channel a … channel h, each the channel's letter as its
    file — picking one makes nothing, the channels always exist; then
    the segment); masks ▸ (the matte and cut, the hand and body masks); every
    effect file this build has; and one more slot on each effect
    instance in the section."""
    gs = edit.graph
    files = gs.files() if gs is not None and hasattr(gs, "files") else None
    spec = _spec(edit)
    out: list[tuple[str, str | None, str]] = [("starter", k, w) for k, w in STARTERS]
    out += [("scene", None, "scene"), ("shape", None, "shape"), ("hands", None, "hands"),
            ("guide", None, "hands guide"),
            ("cloud", None, "point cloud"), ("camera", None, "camera"),
            (INSTANCES_KIND, None, "instances")]
    out += [("pattern", None, "faces pattern"), ("composite", None, "composite"),
            ("switch", None, "switch"),
            *(("channels", port, label) for port, label in channel_switch_ports(spec)),
            ("resize", None, "resize"), ("delay", None, "delay")]
    # media ▸ a new channel and the segment;
    # masks ▸ the matte and the cut
    out += [("channel", None, "channel")]
    out += [("segment", None, "segment"), ("matte", None, "matte"), ("cut", None, "cut"),
            ("handmask", None, "hand mask"), ("bodymask", None, "body mask")]
    out += [("effect", f, f) for f in sorted(files or ())]
    out += [("slot", name, f"slot on {name}") for name in _instances(spec)]
    return out


def _instances(spec) -> list[str]:
    """The effect instances section `spec` holds (by an entry or a wire),
    sorted: what may take another slot."""
    return sorted(n for n in frame_names(spec) if kind_of(n) == "effect") if spec else []


CHANNEL_SWITCH_REFUSAL = ("a switch over the channels goes into a pattern's media "
                          "(pattern.1.media, pattern.2.media …)")


def channel_switch_ports(spec) -> list[tuple[str, str]]:
    """The ports "switch over the channels" feeds, and their picker words:
    each pattern node's media the section names, by number; with none, the
    media of the pattern an add would make."""
    names = frame_names(spec) if spec is not None else set()
    pats = sorted((n for n in names if kind_of(n) == PATTERN_KIND),
                  key=lambda n: rgraph.split_instance(n)[1])
    if not pats:
        pats = [rgraph.node_name(PATTERN_KIND, 1)]
    words = "faces media" if len(pats) == 1 else "{p} media"
    return [(f"{p}.media", words.format(p=p)) for p in pats]


def _channel_switch_port(port: str) -> bool:
    """Is `port` a pattern node's media, what a switch over the channels feeds?"""
    node, _, name = port.rpartition(".")
    return name == "media" and kind_of(node) == PATTERN_KIND


def _frame_doc(spec) -> dict:
    """The section a GRAPH edit starts from: the landed wired frame. With
    none landed, the empty frame the renderer draws for none — an edit
    adds what it lands and nothing else."""
    if spec is not None:
        return spec.to_json()
    return rgraph.read_graph({rgraph.FRAME_KEY: rgraph.WIRED_FRAME}).to_json()


def _doc(edit: Edit) -> dict:
    return _with_frame(copy.deepcopy(_frame_doc(getattr(edit.graph, "spec", None))))


def _spec(edit: Edit):
    """The wired frame the page edits, read."""
    spec = getattr(edit.graph, "spec", None)
    if spec is not None:
        return spec
    gs = edit.graph
    files = gs.files() if gs is not None and hasattr(gs, "files") else None
    try:
        return rgraph.read_graph(_doc(edit), effects=files)
    except rgraph.GraphError:
        return None


def _with_frame(doc: dict) -> dict:
    """`doc` given the wired frame's marker, first (`"frame":
    "wired"`), and its nodes list — what every edit lands."""
    if doc.get(rgraph.FRAME_KEY) != rgraph.WIRED_FRAME or next(iter(doc), None) != rgraph.FRAME_KEY:
        rest = {k: v for k, v in doc.items() if k != rgraph.FRAME_KEY}
        doc.clear()
        doc[rgraph.FRAME_KEY] = rgraph.WIRED_FRAME
        doc.update(rest)
    doc.setdefault("nodes", [])
    return doc


def _frame_order(wires: list[dict]) -> list[dict]:
    """`wires` in the order a load writes a wired frame (the global
    constraints' canonical frame order, `graphmigrate.frame_wires`): the
    section's own wires first, as they stand, then the frame's — the
    scene's geometry, the look-back laid on (its
    occluder, the "add" composite and the dream feeding it), the run,
    All outputs' picture, the recorded picture's composite
    and the look-back's record (`lookback.image`, where the capture was). A
    stable sort: only `scene.geometry` takes several wires, and theirs keep
    their order (it is the draw order). So an edit that brings a frame back
    to a migrated one is that frame again, and the loadable patch is clean."""
    into = {x["to"]: x["from"] for x in wires}
    run: list[str] = []
    head = into.get(f"{rgraph.ALL_OUTPUTS}.image")
    while kind_of(head) == "slot" and head not in run:
        run.insert(0, head)
        head = into.get(f"{head}.image")
    chain = (set(zip([head, *run], [f"{e}.image" for e in run]))
             if head is not None and run else set())
    held = into.get("lookback.image")
    comp = held if kind_of(held) == "composite" else None
    # (the composite laying the trail on: its `over` the look-back or a dream of
    # it — or a migrated look-back's last part, a Trail through its Cuts)
    def trail_end(src: str) -> bool:
        seen: set[str] = set()
        while kind_of(src) == "cut" and src not in seen:
            seen.add(src)
            src = into.get(f"{src}.image", "")
        return kind_of(src) == "slot" and src.partition(".")[0] == "trail"
    lays = {x["to"].rpartition(".")[0] for x in wires
            if (x["from"] in ("lookback", "dream") or trail_end(x["from"]))
            and x["to"].endswith(".over")
            and kind_of(x["to"].rpartition(".")[0]) == "composite"}
    groups = {"scene.geometry": 1, "lookback.occluder": 3,
              "dream.image": 3, f"{rgraph.ALL_OUTPUTS}.image": 6,
              "lookback.image": 10}

    def group(x: dict) -> int:
        if (x["from"], x["to"]) in chain:
            return 5
        if _drawn_edge(x):
            return 11
        node = x["to"].rpartition(".")[0]
        if node in lays and node != comp:
            return 3
        if comp is not None and node == comp:
            return 9
        return groups.get(x["to"], 0)
    return sorted(wires, key=group)


def _drawn_edge(x: dict) -> bool:
    """Whether wire `x` is one of the hidden edges' wires
    (`graphmigrate.drawn_edges`, written last in that order): the faces'
    pattern, the look-back's cover, a guide's hands, a depth."""
    src, dst = x["from"], x["to"]
    node, _, port = dst.rpartition(".")
    return ((kind_of(src) == PATTERN_KIND and port == "faces" and kind_of(node) == SHAPE_KIND)
            or (src, dst) == (COVER_PIN, "lookback.cover")
            or (src == DEPTH_PIN and port == rgraph.DEPTH_PORT)
            or (port == "hands" and kind_of(node) == "guide" and kind_of(src) == "hands"))


def _bus_cuts(edit: Edit) -> rgraph.BusCuts:
    """The bus cuts the loaded patch holds (`edit.loaded_patch.bus`); with
    no loadable patches, the meta controller as it ships: every cable
    standing."""
    return rgraph.bus_cuts_of(getattr(edit, "loaded_patch", None))


def _bus_source(name: str | None) -> bool:
    """Whether `name` is one of All outputs' bus pins (`output.all.image` …)."""
    head, _, port = (name or "").rpartition(".")
    return head == rgraph.ALL_OUTPUTS and port in rgraph.BUS_PORTS


def _land(edit: Edit, doc: dict, label: str, said: str, dry: bool = False,
          bus_cuts: rgraph.BusCuts | None = None) -> str | None:
    """Read `doc` back as a loadable patch would (a note is the refusal, nothing
    changed); else, unless `dry` (or the edit's own `Edit.dry`), the undo step and the landing. `bus_cuts`:
    the loadable patch's bus cuts after the edit, set
    in the same undo step — refused with no loadable patches to hold them."""
    if bus_cuts is not None and bus_cuts != _bus_cuts(edit) and getattr(edit, "loaded_patch", None) is None:
        return BUS_NO_SHOW
    gs = edit.graph
    if gs is None:
        return "no patch is loaded"
    files = gs.files() if hasattr(gs, "files") else None
    _with_frame(doc)
    # a frame node's bare entry is only what keeps it unwired (`_keep_declared`):
    # once a wire names it again, the wire says it
    wired = {n for x in doc.get("wires", []) for n in (x["from"], x["to"].rpartition(".")[0])}
    doc["nodes"] = [e for e in doc["nodes"] if not (
        e.get("kind") in rgraph.FRAME_KINDS and set(e) <= {"kind", "instance"}
        and _node_name(e) in wired
        and not rgraph.entry_declares(e.get("kind"), e.get("instance", 1)))]
    doc["wires"] = _frame_order(doc.get("wires", []))
    if not doc.get("wires"):
        doc.pop("wires", None)
    try:
        spec = rgraph.read_graph(doc, effects=files)
    except rgraph.GraphError as e:
        return str(e)
    if spec.notes:
        return spec.notes[0]
    if dry or getattr(edit, "dry", False):
        return None
    new = spec.to_json()
    same = new == _doc(edit) and getattr(edit.graph, "spec", None) is not None
    if same and (bus_cuts is None or bus_cuts == _bus_cuts(edit)):
        edit.said = "already so"
        return None
    if edit.push is not None:
        edit.push(label)
    if not same:
        gs.land(spec, new)
    if bus_cuts is not None and bus_cuts != _bus_cuts(edit):
        edit.loaded_patch.bus = bus_cuts
    edit.said = said
    return None


def _entry_name(e: dict) -> str | None:
    if e.get("kind") != "effect" or "file" not in e:
        return None
    return rgraph.instance_name(e["file"], e.get("instance", 1))


def _node_name(e: dict) -> str | None:
    """The node a section entry declares, by its name."""
    kind, n = e.get("kind"), e.get("instance", 1)
    if not isinstance(n, int):
        return None
    if kind == "effect":
        return _entry_name(e)
    if kind == "hands":
        return rgraph.wired_hands_name(n)
    if kind == "guide":
        return f"{rgraph.wired_hands_name(n)}.{kind}"
    if kind == "echo":
        return f"echo.{e.get('index')}"
    if kind == "channel":
        c = e.get(rgraph.CHANNEL_KEY, media_first())
        return rgraph.channel_name(c) if isinstance(c, str) else None
    # (`lookback` may be declared again: `lookback.2` — an old frame's, which a
    # load makes public parts)
    if kind in rgraph.ID_RULE_KINDS:
        return rgraph.node_name(kind, n) if n >= 1 else None
    if kind in ("lookback", "scene"):
        return kind if n == 1 else f"{kind}.{n}"
    if kind in rgraph.FRAME_KINDS:
        return kind
    return None


def _named(doc: dict) -> set[str]:
    """Every name section `doc` says: its entries' and its wires' ends."""
    out = {x for x in map(_node_name, doc.get("nodes", [])) if x}
    for x in doc.get("wires", []):
        out |= {canvas_node(x["from"]), canvas_node(x["to"].rpartition(".")[0])}
    return out


def _keep_declared(doc: dict, names: Iterable[str]) -> None:
    """Each frame node of `names` that the section no longer names (its last
    wire just went) kept by its entry — a node unwired stays on the canvas,
    faint ("reaches nothing"), to wire on or delete; an
    effect by its entry, a channel by its entry. A hands node and
    a declared kind keep theirs or need none."""
    named = _named(doc)
    # (a pin is its node's name: `scene.cover` names the scene)
    for name in dict.fromkeys(canvas_node(n) for n in names):
        if name in named:
            continue
        kind = kind_of(name)
        if kind == "guide":
            n = rgraph.split_instance(rgraph.hands_of(name))[1]
            doc["nodes"].append({"kind": kind, **({"instance": n} if n != 1 else {})})
        elif kind in NUMBERED_ADDS:
            n = rgraph.split_instance(name)[1]
            doc["nodes"].append({"kind": kind, **({"instance": n} if n != 1 else {})})
        elif kind in rgraph.FRAME_KINDS:
            doc["nodes"].append({"kind": kind})
        elif kind == "channel":
            doc["nodes"].append(rgraph.ChannelAt(rgraph.channel_letter(name) or "a").to_json())
        elif kind == "effect":
            doc["nodes"].append(_effect_entry(*rgraph.split_instance(name)))
        named.add(name)


def _hands_entry(doc: dict, n: int) -> dict | None:
    return next((e for e in doc.get("nodes", []) if e.get("kind") == "hands"
                 and e.get("instance", 1) == n), None)


def render_wire(edit: Edit, src: str, dst: str, dry: bool = False,
                doc: dict | None = None) -> str | None:
    """A wire `src → dst` into the section (the one into `dst` replaced,
    but a `scene.geometry`'s, which takes several) — that one wire and
    nothing else (no switch or other wire moves with it). From one of All outputs' bus pins it is the meta controller's cable into
    the window's same port (`bus_wire`): the loadable patch's cut, joined, and the
    loadable patch's own wire into that port, if any, gives the port up to it.
    `doc`: the section to wire on, else the landed one."""
    s, why = spec_name(src, edit.render)
    if s is None:
        return why
    d, why = spec_name(knob_pin(dst) or dst, edit.render)
    if d is None:
        return why
    if kind_of(d) is not None:
        return f"{d} is a node, not a port: a wire goes into {rgraph.WIRED_TO_WORDS}"
    w = rgraph.Wire(s, d)
    doc = _doc(edit) if doc is None else doc
    if w == rgraph.CANVAS_FOLLOWS:
        # output 1 back onto the canvas: its default, so the section's own
        # wire into it goes
        gone = [x for x in doc.get("wires", []) if x["to"] == d]
        if not gone:
            return FOLLOWS_ALREADY
        doc["wires"] = [x for x in doc.get("wires", []) if x["to"] != d]
        _keep_declared(doc, [x["from"] for x in gone])
        return _land(edit, doc, f"unwire {d}", FOLLOWS_AGAIN, dry)
    if _bus_source(s):
        if not rgraph.is_bus(w):
            return BUS_SAME_PORT.format(port=s.rpartition(".")[2])
        if getattr(edit, "loaded_patch", None) is None:
            return BUS_NO_SHOW
        gone = [x for x in doc.get("wires", []) if x["to"] == d]
        doc["wires"] = [x for x in doc.get("wires", []) if x["to"] != d]
        _keep_declared(doc, [x["from"] for x in gone])
        return _land(edit, doc, f"wire {w}", f"wired {w}", dry, bus_cuts=_bus_cuts(edit).joining(w))
    wires = doc.get("wires", [])
    if rgraph.is_many_port(d):
        # several wires go in, drawn in section order — a hands node's
        # before the shape's, the order the frame is written in
        keep = [x for x in wires if (x["from"], x["to"]) != (s, d)]
        at = next((i for i, x in enumerate(keep)
                   if x["to"] == d and kind_of(x["from"]) == SHAPE_KIND),
                  len(keep)) if kind_of(s) == "hands" else len(keep)
        doc["wires"] = [*keep[:at], w.to_json(), *keep[at:]]
    else:
        doc["wires"] = [x for x in wires if x["to"] != d] + [w.to_json()]
    # (the drag lands one wire)
    gone = {x["from"] for x in wires if x["to"] == d and x not in doc["wires"]}
    _keep_declared(doc, gone)
    return _land(edit, doc, f"wire {w}", f"wired {w}", dry)


def render_unwire(edit: Edit, cable, dst: str | None = None) -> str | None:
    """Any wire of the section goes — the run's, the look-back's,
    the scene's geometry, a window's — and a frame node it was the last
    mention of is kept by its entry (`_keep_declared`), drawn faint. The one
    refusal left is a wire the section does not have."""
    s: str | None
    if isinstance(cable, VCable) and isinstance(cable.ref, rgraph.Wire):
        s, d = cable.ref.src, cable.ref.dst
        if cable.ref == rgraph.CANVAS_FOLLOWS:
            return FOLLOWS_STAYS
        if rgraph.is_fixture_wire(cable.ref):
            return _cut_bus(edit, cable.ref)
    else:
        if isinstance(cable, VCable):
            src, dst = cable.src_port, cable.dst_port
        else:
            src = cable
        s, why = spec_name(src, edit.render)
        if s is None:
            return why
        if dst is not None:
            d, why = spec_name(dst, edit.render)
            if d is None:
                return why
        else:                                # a port's name alone: whatever is wired into it
            s, d = None, s
        if s is not None and rgraph.Wire(s, d) == rgraph.CANVAS_FOLLOWS:
            return FOLLOWS_STAYS
        if s is not None and rgraph.is_fixture_wire(rgraph.Wire(s, d)):
            return _cut_bus(edit, rgraph.Wire(s, d))
    doc = _doc(edit)
    wires = doc.get("wires", [])
    left = [x for x in wires if not (x["to"] == d and (s is None or x["from"] == s))]
    gone = [x for x in wires if x not in left]
    doc["wires"] = left
    if not gone and s is not None:
        return NO_SUCH_WIRE.format(wire=f"{s} → {d}")
    if not gone:
        # (a window's port with no wire of the loadable patch's: its
        # one cable is the meta controller's bus cable, if it stands)
        port = rgraph.Wire(f"{rgraph.ALL_OUTPUTS}.{d.rpartition('.')[2]}", d)
        if rgraph.is_bus(port) and _bus_cuts(edit).has(port):
            return _cut_bus(edit, port)
        return NO_SUCH_WIRE.format(wire=f"→ {d}")
    _keep_declared(doc, [n for x in gone for n in (x["from"], x["to"].rpartition(".")[0])])
    said = f"{s} → {d}" if s is not None else d
    return _land(edit, doc, f"unwire {d}", f"unwired {said}")


def _cut_bus(edit: Edit, w: rgraph.Wire) -> str | None:
    """The meta controller's bus cable `w` cut in the loaded patch's `bus` — one
    undo step; the window shows nothing on that port
    until the cable is joined again or the loadable patch wires the port."""
    bus_cuts = _bus_cuts(edit)
    if not bus_cuts.has(w):
        return NO_SUCH_WIRE.format(wire=str(w))
    return _land(edit, _doc(edit), f"cut {w}", f"cut the bus cable {w}",
                 bus_cuts=bus_cuts.cutting(w))


def _new_instance(spec, file: str) -> int:
    """The instance of effect `file` an add or an insert makes: 1,
    the file itself, when no wire or node entry in section
    `spec` holds it, else the lowest instance none holds."""
    held: set[int] = set()
    for e in (spec.effects if spec is not None else ()):
        if e.file == file:
            held.add(e.n)
    for w in (spec.all_wires() if spec is not None else ()):
        for end in (w.src, w.node):
            if kind_of(end) in ("effect", "slot"):
                f, n = rgraph.split_instance(rgraph.effect_of(end))
                if f == file:
                    held.add(n)
    return next(n for n in range(1, len(held) + 2) if n not in held)


def _set_after_landing(edit: Edit, name: str, **values) -> None:
    """Node `name`'s params `values` (`<name>.<key>`) set after the
    landing that declared them, in the same undo step (the step `_land`
    pushed is still open this frame, so an undo puts each value back with
    the graph): an effect's switch-on (`_switch_on`), the feedback
    starter's fade level, the hands-over starter's composites' over alpha.
    Nothing to do with no registry to hand (a stand-in section); a
    key the registry has no param for is skipped."""
    reg = getattr(edit.graph, "reg", None) or edit.reg
    if reg is None or edit.dry:
        return
    for key, value in values.items():
        pid = f"{name}.{key}"
        if pid in reg:
            reg[pid].set(value)


def _switch_on(edit: Edit, name: str) -> None:
    """Effect `name`, just added or inserted, switched on
    (`<name>.on`) — `_set_after_landing`."""
    _set_after_landing(edit, name, on=True)


def _effect_entry(file: str, n: int) -> dict:
    """A section's entry for an unwired effect `file`'s instance `n`
    (instance 1: no instance key)."""
    return {"kind": "effect", "file": file, **({"instance": n} if n != 1 else {})}


# what each frame node added from the picker says next
ADDED = {
    "scene": "wire geometry into scene.geometry, and the scene into a picture port",
    "shape": "wire it into scene.geometry",
    "pattern": ("wire it into a shape's faces (shape.1.faces …; unwired, the faces are "
                "plain) and a channel into {name}.media"),
    "guide": "wire it into a composite's over, last (starters ▸ hands over does it on a cable)",
}


# a scene past the first — a second picture of the one world
SCENE_ADDED = ("{name} added: it sees what scene sees ({seen}) through the default camera — "
               "wire a camera into {name}.camera, and it into a picture port")


def next_scene(doc: Mapping) -> int:
    """The scene an add makes: 1 while section `doc` names
    none (by an entry or a wire), else one past the highest it names."""
    held = [rgraph.split_instance(n)[1] for n in _named(doc) if kind_of(n) == "scene"]
    return max(held, default=0) + 1


def _seen_copied(doc: dict, name: str) -> list[str]:
    """Scene `name` sees what the first scene sees: each wire into
    `scene.geometry` copied into `<name>.geometry`, in its order; the sources
    copied."""
    seen = [x["from"] for x in doc.get("wires", []) if x.get("to") == "scene.geometry"]
    doc["wires"] = [*doc.get("wires", []),
                    *({"from": src, "to": f"{name}.geometry"} for src in seen)]
    return seen


NO_CHANNELS = "the patch has no channel: add one from media ▸ channel"
CHANNEL_ADDED = ("{name} added: pick its sources in its side pane and wire it into a "
                 "picture port")
CHANNELS_FULL = f"{len(rgraph.MEDIA_CHANNELS)} channels is the most: delete one to add another"


def media_first() -> str:
    """The letter a channel entry without one names: the first."""
    return rgraph.MEDIA_CHANNELS[0]


def next_channel(doc: Mapping) -> str | None:
    """The channel an add makes: the first letter section `doc` names no
    channel by (an entry or a wire); None when every letter is taken."""
    held = {rgraph.channel_letter(n) for n in _named(doc)}
    return next((c for c in rgraph.MEDIA_CHANNELS if c not in held), None)


def _next(spec, kind: str) -> int:
    """The next instance of a declared kind (`composite`, `switch`, `delay`,
    `resize`) in section `spec`: one past the highest."""
    return max([got.n for k, got in (spec.others if spec is not None else ()) if k == kind],
               default=0) + 1


# what adding a matte, a cut or a segment says
ADD_SAID = {
    "matte": ("{name} added: wire a picture into {name}.image — it makes a mask of it "
              "({name}.from, {name}.key)"),
    "cut": ("{name} added: wire a picture into {name}.image and a mask into {name}.mask — "
            "the picture where the mask passes, see-through elsewhere"),
    "segment": ("{name} added: wire a picture into {name}.image — its pins are {name}.fg, "
                "{name}.bg and {name}.mask"),
    # a point cloud, its device picked on its menu
    "cloud": ("{name} added: pick its device on its menu (device ▸) and wire it into "
              "scene.geometry"),
    "camera": ("{name} added: wire it into a scene's camera — the scene is seen through it; "
               "its orbit ({name}.distance, .yaw, .pitch, .target.*) places it"),
    "handmask": ("{name} added: wire hands into {name}.hands — it makes a mask of the polygon "
                 "their thumbs and index fingers make; wire it into a cut's mask"),
    "bodymask": ("{name} added: wire a point cloud into {name}.cloud — it makes a mask of the "
                 "polygon the body fitted to it makes; wire it into a cut's mask"),
    INSTANCES_KIND: ("{name} added: wire a shape or a point cloud into {name}.geometry and "
                     "{name} into a scene's geometry in its place — {name}.count copies of it"),
}


def render_add(edit: Edit, kind: str, file: str | None = None, **settings) -> str | None:
    edit.placed = ()
    if kind == "starter":
        return render_starter(edit, file or "scene")
    spec = _spec(edit)
    doc = _with_frame(_doc(edit))
    named = _named(doc)
    if kind in NUMBERED_ADDS:
        got = _new_node(edit, spec, doc, kind)
        if isinstance(got, str):
            return got
        edit.added = got[0]
        return _land(edit, doc, f"add {got[0]}", got[1])
    if kind == "guide":
        held = sorted(h.n for h in (spec.hands if spec is not None else ()))
        n = settings.get("instance") or next(
            (k for k in held if f"{rgraph.wired_hands_name(k)}.{kind}" not in named),
            None if held else 1)
        if n is None or f"{rgraph.wired_hands_name(n)}.{kind}" in named:
            return IN_ALREADY.format(label=label_of(f"{rgraph.wired_hands_name(n or 1)}.{kind}"))
        if _hands_entry(doc, n) is None:
            # (a guide draws a hands node: the first is added with it)
            doc["nodes"].append({"kind": "hands", **({"instance": n} if n != 1 else {})})
        name = edit.added = f"{rgraph.wired_hands_name(n)}.{kind}"
        doc["nodes"].append({"kind": kind, **({"instance": n} if n != 1 else {})})
        return _land(edit, doc, f"add {name}", f"{label_of(name)} added: {ADDED[kind]}")
    if kind == "hands":
        held = {h.n for h in (spec.hands if spec is not None else ())}
        held |= {e.get("instance", 1) for e in doc.get("nodes", []) if e.get("kind") == "hands"}
        if not held:
            # the first hands node: drawn in the scene where there is one,
            # else drawn nowhere until a wire puts it into a scene
            first = edit.added = rgraph.wired_hands_name(1)
            doc["nodes"].insert(0, {"kind": "hands"})
            if "scene" in named:
                doc["wires"] = [*doc.get("wires", []), {"from": first, "to": "scene.geometry"}]
                said = "Hands added, drawn in the scene"
            else:
                said = "Hands added: wire them into a scene's geometry"
            return _land(edit, doc, f"add {first}", said)
        n = max(held) + 1
        doc["nodes"].append({"kind": "hands", "instance": n})
        name = edit.added = rgraph.wired_hands_name(n)
        return _land(edit, doc, f"add {name}", f"{label_of(name)} added: wire it into "
                                               "a scene's geometry")
    if kind == "slot":
        return add_slot(edit, file or "")
    if kind in ("effect", "switch", "composite", "delay", "resize", "scene",
                "channel", *ADD_SAID):
        got = _new_node(edit, spec, doc, kind, file, **settings)
        if isinstance(got, str):
            return got
        name = edit.added = got[0]
        # on no wire — it reaches nothing until it is wired in;
        # an effect is switched on, so wiring it in shows it
        why = _land(edit, doc, f"add {name}", got[1])
        if why is None and kind == "effect":
            _switch_on(edit, name)
        return why
    return f"no node kind {kind!r}: the picker adds what its groups list"


def render_starter(edit: Edit, which: str = "scene", cable=None) -> str | None:
    """A starter: its pre-wired group in one landing — one undo step — every node and
    cable ordinary after it. `edit.placed` is what it added, left to right
    (a node already in the section, a channel, All outputs stay where they
    sit: the page places only these).

    - **scene**: `shape → scene.geometry`, `scene → output.all.image` (in
      place of whatever fed All outputs; the shape and the scene kept when
      the section has them) — plain faces, no pattern wire.
    - **tracers**: a new delay keeping 8 pictures at 30
      Hz read by a new Trail laid add, added on the picture by a new
      composite (blend add): `picture → delay.<n>.image`, `delay → trail.stack`,
      `picture → composite.<n>.under`, `trail → composite.<n>.over`, the composite
      where the picture went. Never refused for a second: each is its own.
    - **tracers+dream**: the same with `trail → dream.image`, `dream →
      composite.over`.
    - **dream**: `picture → dream.image`, `→ composite.<n>.under`, `dream →
      composite.over` (blend over: the dream is its picture, dreamed).
    - **cut-out**: a new segment and a new composite,
      `channel.a → segment.<n>.image`, `segment.<n>.fg → composite.<n>.over`, `scene →
      composite.under`, `composite → output.all.image` — never refused.
    - **feedback**: a delay loop with a blend — a
      new composite spliced onto the cable by the insert table (`picture →
      composite.over`, `composite → dst`), `composite → delay.image`,
      `delay → fade.image`, `fade → composite.<n>.under`, the fade's level
      `FEEDBACK_LEVEL` (`_feedback_starter`) — never refused for a second:
      there may be many, each its own three nodes. From the picker, a scene
      whose picture is not one thing is refused in words (no dead wire).

    The scene chain and the cut-out take All outputs' picture: the words
    name what fed it before (`STARTER_REPLACED`).

    The picture is `cable`'s source and the composite goes where the cable
    went; with no cable, the scene, the composite into the one picture
    port the scene feeds. Where that is not one thing (no scene; the scene
    feeding no picture port, or several) the starter wires what it can and
    the words name what is left unwired — it never guesses. A dream
    already in the section is refused in words (one live dream)."""
    edit.placed = ()
    label = dict(STARTERS).get(which)
    if label is None:
        return NO_STARTER.format(which=which)
    src = dst = None
    if cable is not None:
        if which not in CABLE_STARTERS:
            return NO_CABLE_STARTER.format(label=label)
        src, dst, why = _cable_ends(edit, cable)
        if why is not None:
            return why
    doc = _with_frame(_doc(edit))
    before = _named(doc)
    # (All outputs' picture, under the hands laid over it: a starter that
    # takes it leaves them on)
    all_in = picture_port(_spec(edit), f"{rgraph.ALL_OUTPUTS}.image", overlay_groups(edit))
    if which == "feedback":
        if cable is None:                   # the picker: the scene's one picture, as tracers
            src, dst, n = _scene_feed(doc)
            if src is not None and dst is None:         # not one thing: refused, no dead wire
                return (FEEDBACK_MANY_FEEDS.format(src=src, n=n) if n
                        else FEEDBACK_NO_FEED.format(src=src))
        return _feedback_starter(edit, doc, before, label, src, dst)
    if which == "hands":
        if cable is None:
            src, dst, n = _scene_feed(doc)
            if src is not None and dst is None and n:
                return HANDS_MANY_FEEDS.format(src=src, n=n)
            if dst is None:
                src = None
        return _hands_starter(edit, doc, before, label, src, dst)
    if which == "scene":
        was = _was_into(doc, all_in, "scene")
        wires = [x for x in doc.get("wires", []) if x["to"] != all_in]
        nodes = doc.setdefault("nodes", [])
        for entry in SCENE_NODES:
            if entry not in nodes and not any(e.get("kind") == entry["kind"] for e in nodes):
                nodes.append(dict(entry))
        for a, b in SCENE_CHAIN:
            if b == f"{rgraph.ALL_OUTPUTS}.image":
                b = all_in
            if {"from": a, "to": b} not in wires:
                wires.append({"from": a, "to": b})
        doc["wires"] = wires
        return _started(edit, doc, before, SHAPE, NEW_CAMERA, "scene", label=label,
                        said=STARTER_SAID + was)
    if which == "cut-out":
        # `channel.<c> → segment.<n>.image`, `segment.fg →
        # composite.over`, `scene → composite.under`, `composite →
        # output.all.image` — a new channel, a new segment and a new
        # composite (there may be many of each), in place of what fed All
        # outputs' picture, said
        spec = _spec(edit)
        c = next_channel(doc)
        if c is None:
            return CHANNELS_FULL
        feed = rgraph.channel_name(c)
        seg = rgraph.SegmentAt(_next(spec, "segment"))
        comp = rgraph.CompositeAt(_next(spec, "composite"), "over")
        was = _was_into(doc, all_in, comp.name)
        wires = [x for x in doc.get("wires", []) if x["to"] != all_in]
        wires += [{"from": a, "to": b} for a, b in (
            (feed, f"{seg.name}.image"), (f"{seg.name}.fg", f"{comp.name}.over"),
            ("scene", f"{comp.name}.under"), (comp.name, all_in))]
        doc["wires"] = wires
        doc["nodes"] += [seg.to_json(), comp.to_json()]
        shaped = any(x["to"] == "scene.geometry" for x in wires)
        said = (CUT_OUT_SAID.format(feed=feed, seg=seg.name, comp=comp.name) + was
                + ("" if shaped else CUT_OUT_NO_SHAPE))
        return _started(edit, doc, before, feed, "scene", seg.name, comp.name, label=label,
                        said=said)
    looks = which in ("tracers", "tracers+dream")
    dreams = which in ("tracers+dream", "dream")
    unwired: list[str] = []
    if cable is None:
        src, dst, n = _scene_feed(doc)
        if src is not None and dst is None:
            unwired.append("the composite's picture (the scene feeds "
                           + ("no picture port" if not n else f"{n} ports") + ")")
    spec = _spec(edit)
    comp = rgraph.CompositeAt(_next(spec, "composite"), "add" if looks else "over")
    wires = list(doc.get("wires", []))
    if dst is not None:     # (what fed picture port `dst` — one wire: the composite does now)
        wires = [x for x in wires if x["to"] != dst]
    order: list[str] = []
    new: list[tuple[str, str]] = []
    ins = [f"{comp.name}.under"]
    head = None
    if looks:
        # the look-back's tracers from public parts — a
        # delay keeping `TRACERS_DEPTH` pictures at `TRACERS_HZ`, a Trail
        # laying them added, a composite adding the trail on the picture
        got = _new_node(edit, spec, doc, "effect", TRACERS_FILE)
        if isinstance(got, str):
            return got
        trail = got[0]
        delay = rgraph.DelayAt(_next(spec, "delay"))
        doc["nodes"].append(delay.to_json())
        order += [delay.name, trail]
        new.append((delay.name, f"{rgraph.picture_of(trail)}.stack"))
        head, ins = rgraph.picture_of(trail), [f"{delay.name}.image", *ins]
    dream_parts: tuple[str, str, str | None] | None = None
    if dreams:
        # the dream's chain, as a saved dream opens — a
        # Resize keyed (brightness is coverage), the dream, a Fade at its mix,
        # laid over. On the tracers, added: the trail's own alpha is its
        # coverage, so no key and no Fade — with no dream result the trail is
        # added as it was
        resize = rgraph.ResizeAt(_next(spec, "resize"))
        doc["nodes"].append(resize.to_json())
        got = _new_node(edit, spec, doc, "effect", "dream")
        if isinstance(got, str):
            return got
        dream = got[0]
        fade = None
        if not looks:
            got = _new_node(edit, spec, doc, "effect", "fade")
            if isinstance(got, str):
                return got
            fade = got[0]
            doc[rgraph.KEYS_KEY] = sorted({*doc.get(rgraph.KEYS_KEY, ()), resize.name})
        order += [resize.name, dream, *([fade] if fade else [])]
        d_pic = rgraph.picture_of(dream)
        f_pic = rgraph.picture_of(fade) if fade else None
        new += [(resize.name, f"{d_pic}.image"), *([(d_pic, f"{f_pic}.image")] if fade else [])]
        if head is not None:
            new.append((head, f"{resize.name}.image"))
        else:
            ins = [f"{resize.name}.image", *ins]
        head = f_pic or d_pic
        dream_parts = (resize.name, dream, fade)
    new.append((head, f"{comp.name}.over"))
    if src is not None:
        new = [(src, p) for p in ins] + new
    else:
        unwired.insert(0, ", ".join(ins) + " (no scene: wire a picture into them)")
    if dst is not None:
        new.append((comp.name, dst))
    elif src is None:
        unwired.append("the composite's picture")
    doc["wires"] = wires + [{"from": a, "to": b} for a, b in new]
    doc["nodes"].append(comp.to_json())
    order.append(comp.name)
    said = (f"{label}: {' → '.join(order)}" + (f" over {src}" if src else "")
            + (f" → {dst}" if dst else "")
            + (" — left unwired: " + "; ".join(unwired) if unwired else ""))
    why = _started(edit, doc, before, *order, label=label, said=said)
    if why is not None:
        return why
    if looks:
        _set_after_landing(edit, order[1], on=True, lay=TRACERS_LAY)
        _set_delay_after_landing(edit, order[0], depth=TRACERS_DEPTH, every=1, hz=TRACERS_HZ)
    if dream_parts is not None:
        resize, dream, fade = dream_parts
        _set_after_landing(edit, dream, on=True, mix=1.0, blend=0)
        _set_delay_after_landing(edit, resize, size=DREAM_SIZE,
                                 aspect=0, fit=0, filter=0)
        if fade is not None:
            _set_after_landing(edit, fade, on=True, mix=1.0, level=DREAM_LEVEL)
            _set_params_after_landing(edit, {f"{resize}.key.{k}": x
                                             for k, x in DREAM_KEY.items()})
    # (one primitive, picture in and picture out, folded
    # as a migrated look-back or dream is — "trail", or "dream" with a dream)
    if edit._groups() is not None and not edit.dry:
        edit.land_group({"name": DREAM_GROUP if dreams else LB_GROUP,
                         "nodes": [f"render:{m}" for m in order]})
    return None


def _set_params_after_landing(edit: Edit, values: dict) -> None:
    """Params `values` (whole ids) set after the landing that declared them,
    in the same undo step — as `_set_after_landing` does an effect's (a
    dream starter's key on its Resize)."""
    reg = getattr(edit.graph, "reg", None) or edit.reg
    if reg is None or edit.dry:
        return
    for pid, value in values.items():
        if pid in reg:
            reg[pid].set(value)


def _set_delay_after_landing(edit: Edit, name: str, **values) -> None:
    """Delay `name`'s params `values` (`<name>.<key>`) set after the landing
    that declared them, in the same undo step — as `_set_after_landing` does
    an effect's (the tracers' delay, 8 pictures at 30 Hz)."""
    reg = getattr(edit.graph, "reg", None) or edit.reg
    if reg is None or edit.dry:
        return
    for key, value in values.items():
        pid = f"{name}.{key}"
        if pid in reg:
            reg[pid].set(value)


def _was_into(doc: dict, port: str, keep: str) -> str:
    """`STARTER_REPLACED`'s words for what fed `port` in section `doc`
    before a starter takes it, but
    `keep` — the starter's own feed, when it was already there; "" when
    nothing else fed it."""
    was = [x["from"] for x in doc.get("wires", []) if x["to"] == port and x["from"] != keep]
    return STARTER_REPLACED.format(was=", ".join(was)) if was else ""


def _picture_port(port: str) -> bool:
    """Whether `port` (`node.port`) takes a picture (not a depth, not geometry)."""
    node, _, p = port.rpartition(".")
    return _takes(kind_of(node), node).get(p) == IMAGE and p != rgraph.DEPTH_PORT


def _started(edit: Edit, doc: dict, before: set[str], *order: str, label: str,
             said: str) -> str | None:
    """Land a starter's `doc` (one undo step, named for its `label`); on a
    landing, `edit.placed` the names of `order` the section did not have
    before (`before`) — what the page lays out left to right."""
    why = _land(edit, doc, f"starter: {label}", said)
    if why is None and edit.said != "already so":
        after = _named(_doc(edit))
        edit.placed = tuple(n for n in order if n in after and n not in before)
    return why


def _scene_feed(doc: dict) -> tuple[str | None, str | None, int]:
    """The picture a starter from the picker (no cable) is laid on: the
    scene, the one picture port it feeds, and how many it feeds — (None,
    None, 0) with no scene; (scene, None, n) where it feeds no picture port
    or several (the tracers and the dream then wire what they can and say
    the rest; feedback refuses: neither guesses)."""
    if "scene" not in _named(doc):
        return None, None, 0
    feeds = [x["to"] for x in doc.get("wires", []) if x["from"] == "scene"
             and _picture_port(x["to"])]
    return "scene", feeds[0] if len(feeds) == 1 else None, len(feeds)


def _feedback_starter(edit: Edit, doc: dict, before: set[str], label: str,
                      src: str | None, dst: str | None) -> str | None:
    """The feedback starter (`FEEDBACK_FILE`,
    `FEEDBACK_LEVEL`): a new composite (laid over), a new delay and a new
    fade instance, in one landing. On picture cable `src → dst` the
    composite goes onto the cable through the insert table's splice
    (`_onto`, as insert ▸ composite would: `src → composite.<n>.over`,
    `composite → dst`); the loop is `composite → delay.<n>.image`, `delay →
    fade.image`, `fade → composite.under`, legal because it passes through
    the delay. With no cable and no scene (the picker on a blank canvas)
    the loop is made and its two open ends said. After the landing, in the
    same undo step (`_set_after_landing`): the fade on, its level
    `FEEDBACK_LEVEL`. `placed` is delay, fade, composite — the loop left to
    right; `added` the composite. Never refused for a second instance: each
    is its own three nodes."""
    spec = _spec(edit)
    got = _new_node(edit, spec, doc, "effect", FEEDBACK_FILE)
    if isinstance(got, str):
        return got
    fx = got[0]
    comp = rgraph.CompositeAt(_next(spec, "composite"), "over")
    delay = rgraph.DelayAt(_next(spec, "delay"))
    doc["nodes"] += [comp.to_json(), delay.to_json()]
    words = {"comp": comp.name, "delay": delay.name, "fx": fx, "level": FEEDBACK_LEVEL}
    if src is not None and dst is not None:
        _onto(doc, src, dst, comp.name, "over")
        said = FEEDBACK_SAID.format(src=src, dst=dst, **words)
    else:
        said = FEEDBACK_LOOP_SAID.format(**words) + FEEDBACK_UNWIRED.format(comp=comp.name)
    doc["wires"] = [*doc.get("wires", []),
                    {"from": comp.name, "to": f"{delay.name}.image"},
                    {"from": delay.name, "to": f"{rgraph.picture_of(fx)}.image"},
                    {"from": rgraph.picture_of(fx), "to": f"{comp.name}.under"}]
    why = _started(edit, doc, before, delay.name, fx, comp.name, label=label, said=said)
    if why is None:
        edit.added = comp.name
        _set_after_landing(edit, fx, on=True, level=FEEDBACK_LEVEL)
    return why


def _free_hands(doc: dict) -> int:
    """The hands node a hands-over starter draws: the first the section
    holds that has no guide and no wire out (drawn nowhere yet), else one
    past the highest."""
    named = _named(doc)
    held = sorted({e.get("instance", 1) for e in doc.get("nodes", [])
                   if e.get("kind") == "hands"}
                  | {rgraph.split_instance(x)[1] for x in named if kind_of(x) == "hands"})
    fed = {x["from"] for x in doc.get("wires", [])}
    for n in held:
        name = rgraph.wired_hands_name(n)
        if name not in fed and f"{name}.guide" not in named:
            return n
    return max(held, default=0) + 1


def _hands_starter(edit: Edit, doc: dict, before: set[str], label: str,
                   src: str | None, dst: str | None) -> str | None:
    """The hands-over starter on picture cable `src → dst` (None: from the
    picker with no picture to lay them on — the two composites are left to
    wire): a hands node (`_free_hands`) in a new scene of its own (no
    camera wired: the default camera, the reference eye the hands are
    calibrated to), that scene laid over `src` by a new composite, and the
    hands' guide laid over that by a second, which takes the cable's place
    into `dst`; both composites' over alpha `framewords.HANDS_ALPHA`. One
    landing, one undo step; the five nodes one folded group
    (`HANDS_GROUP`)."""
    spec = _spec(edit)
    n = _free_hands(doc)
    hands = rgraph.wired_hands_name(n)
    guide = f"{hands}.guide"
    if _hands_entry(doc, n) is None:
        doc["nodes"].append({"kind": "hands", **({"instance": n} if n != 1 else {})})
    k = next_scene(doc)
    scene = "scene" if k == 1 else f"scene.{k}"
    if k != 1:
        doc["nodes"].append({"kind": "scene", "instance": k})
    c = _next(spec, "composite")
    a = rgraph.CompositeAt(c, "over")
    b = rgraph.CompositeAt(c + 1, "over")
    doc["nodes"] += [a.to_json(), b.to_json()]
    wires = list(doc.get("wires", []))
    if dst is not None:
        wires = [x for x in wires if x["to"] != dst]
    new = [(hands, f"{scene}.geometry"), (hands, f"{guide}.hands"),
           (scene, f"{a.name}.over"), (a.name, f"{b.name}.under"), (guide, f"{b.name}.over")]
    words = {"a": a.name, "b": b.name, "hands": hands, "scene": scene, "guide": guide}
    if src is not None and dst is not None:
        new += [(src, f"{a.name}.under"), (b.name, dst)]
        said = HANDS_SAID.format(src=src, dst=dst, **words)
    else:
        said = (HANDS_SAID.format(src="a picture", dst="where it went", **words)
                + HANDS_UNWIRED.format(**words))
    doc["wires"] = wires + [{"from": s, "to": d} for s, d in new]
    order = (hands, scene, a.name, guide, b.name)
    why = _started(edit, doc, before, *order, label=label, said=said)
    if why is None:
        edit.added = b.name
        for comp in (a.name, b.name):
            _set_after_landing(edit, comp, over_alpha=HANDS_ALPHA)
        if edit._groups() is not None and not edit.dry:
            grouped = {m for g in edit._groups() for m in g.get("nodes", ())}
            edit.land_group({"name": HANDS_GROUP,
                             "nodes": [f"render:{m}" for m in order
                                       if f"render:{m}" not in grouped]})
    return why


def picture_feeds(edit: Edit, name: str) -> list[tuple[str, str]] | None:
    """The picture cables out of node `name` — (its name, the port each
    feeds), the cables feedback can be added after (a node
    menu's "add feedback after"); [] for a picture node that feeds nothing,
    None for a node that makes no picture (a geometry, a window, a matte)
    or makes it on a pin (a segment's `fg`: a pin is no cable's source,
    `_cable_ends`' rule). An effect's node is its slot 1's picture
    (`graph.picture_of`). Read off the section's wires as they stand — no
    copy of the section, since a menu asks every frame it is open."""
    name = rgraph.picture_of(name)
    kind = kind_of(name)
    ports = insert_ports(name)
    if (kind is None or _makes(kind, name) != IMAGE or _bus_source(name)
            or (ports is not None and ports[1] != name)):
        return None
    spec = _spec(edit)
    return [(w.src, w.dst) for w in (spec.wires if spec is not None else ())
            if w.src == name and _picture_port(w.dst)]


def render_channel_switch(edit: Edit, port: str) -> str | None:
    """A new switch over the patch's channels (the first eight, by letter)
    into `port` (a pattern's media, `pattern.1.media`) in one landing —
    `channel.a … → in1 …`, the switch into the port in place of whatever fed
    it — and its `select` the channel that fed the port (through a switch
    already there, at that switch's pick), else 1, in the same undo step —
    a knob picks the faces' channel in one gesture. A patch with no channel
    is refused."""
    if not _channel_switch_port(port):
        return CHANNEL_SWITCH_REFUSAL
    spec = _spec(edit)
    letters = list(spec.channel_letters() if spec is not None else ())[:len(rgraph.SWITCH_PORTS)]
    if not letters:
        return NO_CHANNELS
    reg = getattr(edit.graph, "reg", None) or edit.reg
    selects: dict[str, int] = {}
    for sw in (spec.switches if spec is not None else ()):
        pid = f"{sw.name}.select"
        if reg is not None and pid in reg:
            selects[sw.name] = reg[pid].value
    ch = rgraph.channel_into(spec.wires if spec is not None else (), port, selects)
    k = letters.index(ch) + 1 if ch in letters else 1
    sw = rgraph.SwitchAt(_next(spec, "switch"))
    doc = _with_frame(_doc(edit))
    doc["nodes"].append(sw.to_json())
    doc["wires"] = [x for x in doc.get("wires", []) if x["to"] != port] + [
        {"from": rgraph.channel_name(c), "to": f"{sw.name}.in{i}"}
        for i, c in enumerate(letters, 1)] + [{"from": sw.name, "to": port}]
    over = letters[0] if len(letters) == 1 else f"{letters[0]} … {letters[-1]}"
    why = _land(edit, doc, f"switch over the channels into {port}",
                f"{sw.name} over channels {over} into {port}, at {letters[k - 1]}")
    if why is None:
        edit.added = sw.name
        pid = f"{sw.name}.select"
        if reg is not None and pid in reg and not getattr(edit, "dry", False):
            reg[pid].set(k)
    return why


def _touches(x: dict, names: set[str]) -> bool:
    # (a wire from a node's pin — `scene.cover` — touches the node, and a
    # wire of an effect's slot touches the effect)
    node = x["to"].rpartition(".")[0]
    return (x["from"] in names or canvas_node(x["from"]) in names
            or node in names or canvas_node(node) in names)


# ---- any picture node onto a picture cable, out of its place ----
#
# Effects, composites, patterns and channels all consume or produce
# pictures, so any of them may be dropped onto a picture cable and the
# wires remapped; a composite asks whether the cable goes over or under.

# every picture node kind the drop and the cable menu splice: kind → (its
# picture inlets — one is taken without asking, several are asked, none is a
# source that takes the cable over — and the pin its picture comes out of:
# "" for the node itself, else `<node>.<pin>`). A kind not here never
# splices (`drop_refusal` says why).
INSERT_PORTS: dict[str, tuple[tuple[str, ...], str]] = {
    "effect": (("image",), ""), "slot": (("image",), ""), "delay": (("image",), ""),
    "resize": (("image",), ""),
    "cut": (("image",), ""), "segment": (("image",), "fg"),
    "composite": (("under", "over"), ""), "switch": (rgraph.SWITCH_PORTS, ""),
    "pattern": (("media",), ""),
    "channel": ((), ""),
}
GEOMETRY_NODE = ("{label} makes geometry, not a picture: it goes into scene.geometry, not "
                 "onto a cable")
SCENE_NODE = "{label} takes geometry, not a picture: it does not go onto a cable"
HANDS_NODE = ("{label} draws the hands over a picture: wire it into a composite's over "
              "(starters ▸ hands over does it on a cable), it does not go onto a cable")
MASK_NODE = "{label} makes a mask, not a picture: wire it into a cut's mask, not onto a cable"
OUTPUT_NODE = "{label} is a window: a picture is wired into it, it goes onto no cable"
NOT_ON_CABLE = "{label} does not go onto a cable"
NO_PICTURE_CABLE = "{wire} is no picture cable: a node goes onto a picture cable"
PICK_INLET = "{name} takes {ports}: say which takes {src}"
NOT_AN_INLET = "{name} has no {port} inlet: its inlets are {ports}"
NOT_INSERTABLE = "{kind} is not inserted from a cable's menu"
CHANNEL_INSERT = "a channel is picked from media ▸ and dragged onto the cable"
ON_CABLE_ALREADY = "{name} is on that cable already"
# what the landing says (`Edit.said`)
MOVED = "{name} moved: {s} → {name} → {d}"
MOVED_INTO = "{name} moved: {s} → {name} {port} → {d}"
INSERTED = "{name} inserted: {s} → {name} → {d}"
INSERTED_INTO = "{name} inserted: {s} → {name} {port} → {d}"
TOOK_OVER = "{name} feeds {d} instead of {s}"
OPEN_INLETS = "; {name} {ports} {verb} open"
FEEDS_NOTHING = "; {name} feeds nothing now"
LOST_FEED = "; {ports} fed by nothing now"


def _inlets_of(name: str) -> tuple[tuple[str, ...], str] | None:
    """`INSERT_PORTS`' entry for node `name`, an effect's (or its slot's) read
    off its file: a generator with no input port (`@takes image none`:
    Colour, Point …) has no inlet — it splices as a source, as a channel."""
    kind = kind_of(name) or ""
    got = INSERT_PORTS.get(kind)
    if got is not None and kind in ("effect", "slot") and \
            "image" not in rgraph.effect_ports(rgraph.effect_of(name))[1]:
        return (), got[1]
    return got


def insert_ports(name: str) -> tuple[tuple[str, ...], str] | None:
    """Node `name`'s splice ports (`INSERT_PORTS`, an effect's its file's):
    (its inlet ports, each as `<name>.<port>`, and its outlet pin — the
    node, or `<name>.<pin>`), or None for a kind that never splices."""
    got = _inlets_of(name)
    if got is None:
        return None
    ins, out = got
    name = rgraph.picture_of(name)              # (an effect's pictures are its slot's)
    return tuple(f"{name}.{p}" for p in ins), f"{name}.{out}" if out else name


def inlet_choices(name: str) -> tuple[str, ...]:
    """The inlets a drop of node `name` asks between (a composite's under
    and over, a switch's in1 … in8): empty when there is nothing to ask."""
    got = INSERT_PORTS.get(kind_of(name) or "")
    return got[0] if got is not None and len(got[0]) > 1 else ()


def is_source(name: str) -> bool:
    """Does node `name` make a picture from no picture (a channel; a
    generator with no input port, Colour)? Dropped on a cable it takes the
    cable over: it feeds the port instead."""
    got = _inlets_of(name)
    return got is not None and not got[0]


def drop_refusal(name: str, label: str | None = None) -> str | None:
    """Why node `name` never goes onto a cable (no kind of `INSERT_PORTS`:
    a geometry, the hands' guide, a matte, a window), in words;
    None for a picture node."""
    kind = kind_of(name)
    if kind in INSERT_PORTS:
        return None
    label = label or label_of(name)
    if kind in ("shape", "hands", "cloud", INSTANCES_KIND):
        return GEOMETRY_NODE.format(label=label)
    if kind == "scene":
        return SCENE_NODE.format(label=label)
    if kind == "guide":
        return HANDS_NODE.format(label=label)
    if kind in ("matte", "handmask", "bodymask"):
        return MASK_NODE.format(label=label)
    if kind in ("output", rgraph.ALL_OUTPUTS):
        return OUTPUT_NODE.format(label=label)
    return NOT_ON_CABLE.format(label=label)


def ports_words(ports: Iterable[str]) -> str:
    """Ports in words: "under, over"; many, "in2 … in8"."""
    ports = list(ports)
    if len(ports) > 3:
        return f"{ports[0]} … {ports[-1]}"
    return ", ".join(ports)




def insert_items(edit: Edit) -> list[tuple[str, str, str | None]]:
    """The cable menu's insert ▸ items after effects ▸ (`INSERT_MENU`):
    (kind, label, why it is disabled; None when it may be inserted — every
    kind may be: each insert makes a new node)."""
    return [(kind, label, None) for kind, label in INSERT_MENU]


def _bypass_takes(src: str, dst: str) -> bool:
    """Whether port `dst` takes what node `src` makes, as a bypass would wire
    it: a picture never goes into a field port (a knob's, an effect's
    `field`); anything else is as the read of the section says."""
    node = dst.rpartition(".")[0]
    want = rgraph.takes_of(node, rgraph.wire_node_kind(node)).get(
        dst.rpartition(".")[2])
    makes = rgraph.makes_of(src, rgraph.wire_node_kind(src))
    return not (want == FIELD and makes not in (FIELD, None))


def _lift(doc: dict, name: str) -> list[str]:
    """Node `name` out of where its picture goes, in section `doc`: the
    wire into its primary inlet (an effect's `image`, a composite's
    `under`, a switch's `in1`: `INSERT_PORTS`' first) and every wire out
    of its outlet gone, and what fed it wired on into each port it fed —
    the chain closed over it. A wire into any other inlet (an effect's
    `aux`, a composite's `over`) stays; an instance-1 effect left on no wire stays named, unreached. With
    nothing wired in (a source, or a node fed by nothing), its wires out
    simply go: the ports they fed are returned, fed by nothing now."""
    ports = insert_ports(name)
    pic = rgraph.picture_of(name)
    ins, out = ports if ports is not None else ((f"{pic}.image",), pic)
    wires = doc.get("wires", [])
    into = next((x for x in wires if x["to"] == ins[0]), None) if ins else None
    outs = [x for x in wires if x["from"] == out]
    keep = [x for x in wires if x is not into and not any(x is o for o in outs)]
    lost: list[str] = []
    if into is not None:
        # (a bypass keeps what the cable out said —
        # a knob's depth — and a port that cannot take what fed the node, a
        # picture into a field or a knob, is left fed by nothing)
        for o in outs:
            if _bypass_takes(into["from"], o["to"]):
                keep.append({**o, "from": into["from"]})
            else:
                lost.append(o["to"])
    else:
        lost = [o["to"] for o in outs]
    doc["wires"] = keep
    # (a node a lost cable was the last mention of stays on the canvas by its
    # entry, its knobs kept, as an unwire leaves it)
    _keep_declared(doc, [t.rpartition(".")[0] for t in lost
                         if canvas_node(t.rpartition(".")[0]) != canvas_node(name)])
    # an effect left on no wire is kept, named (unreached, faint)
    if kind_of(name) == "effect" and not any(_touches(x, {name}) for x in keep) \
            and not any(_entry_name(e) == name for e in doc.get("nodes", [])):
        doc.setdefault("nodes", []).append(_effect_entry(*rgraph.split_instance(name)))
    return lost


def _onto(doc: dict, s: str, d: str, name: str, inlet: str | None = None) -> None:
    """Node `name` onto the cable `s → d` in section `doc`: `s → name.<inlet>`
    (its one inlet, or the one chosen of several; none for a source, which
    only feeds), `name → d` (its outlet pin) — whatever went into `d`
    before (the wire into its port) replaced, and
    whatever went into the chosen inlet."""
    ports = insert_ports(name)
    pic = rgraph.picture_of(name)
    ins, out = ports if ports is not None else ((f"{pic}.image",), pic)
    into = f"{pic}.{inlet}" if inlet else (ins[0] if ins else None)

    # (an instance 1 kept unwired is named by its wires again — but
    # one that declares slots keeps its entry)
    doc["nodes"] = [e for e in doc.get("nodes", []) if not (
        _entry_name(e) == name and e.get("instance", 1) == 1 and "slots" not in e)]
    wires = doc.get("wires", [])
    if rgraph.is_many_port(d):
        kept = [x for x in wires if (x["from"], x["to"]) != (s, d)]
    else:
        kept = [x for x in wires if x["to"] != d]
    if into is not None:
        kept = [x for x in kept if x["to"] != into]
        kept.append({"from": s, "to": into})
    doc["wires"] = kept + [{"from": out, "to": d}]
    # a source taken over (a channel's, a generator's landing) whose last wire
    # that was stays on the canvas unwired, as `render_wire` keeps a node
    _keep_declared(doc, [x["from"] for x in wires if x not in doc["wires"]])


def _feeds(doc: dict, name: str) -> bool:
    """Does anything in section `doc` take node `name`'s picture (or one of
    its pins')?"""
    return any(x["from"] == name or rgraph.pin_node(x["from"]) == name
               for x in doc.get("wires", []))


def _open_inlets(doc: dict, name: str) -> list[str]:
    """Of node `name`'s several inlets, the ones nothing is wired into."""
    ports = insert_ports(name)
    if ports is None or len(ports[0]) < 2:
        return []
    into = {x["to"] for x in doc.get("wires", [])}
    return [p.rpartition(".")[2] for p in ports[0] if p not in into]


def _said_onto(doc: dict, name: str, s: str, d: str, inlet: str | None,
               lost: Iterable[str], moved: bool) -> str:
    """The landing's words: the splice, the inlets left open, a source
    `s` left feeding nothing, the ports a lifted source no longer feeds."""
    if is_source(name):
        words = TOOK_OVER.format(name=name, s=s, d=d)
        fed = rgraph.pin_node(s) or s
        if kind_of(fed) not in (None, rgraph.GROUND) and not _bus_source(s) \
                and not _feeds(doc, fed):
            words += FEEDS_NOTHING.format(name=fed)
    elif inlet:
        words = (MOVED_INTO if moved else INSERTED_INTO).format(name=name, s=s, d=d, port=inlet)
    else:
        words = (MOVED if moved else INSERTED).format(name=name, s=s, d=d)
    open_ = _open_inlets(doc, name)
    if open_:
        words += OPEN_INLETS.format(name=name, ports=ports_words(open_),
                                    verb="is" if len(open_) == 1 else "are")
    lost = [p for p in lost if p != d]
    if lost:
        words += LOST_FEED.format(ports=", ".join(lost))
    return words


def splice_target(edit: Edit, cable, name: str, ports) -> str | None:
    """May a patch named `name` with `ports` be spliced into `cable` (a
    browser line dropped on it)? A picture cable of the section
    (`_cable_ends`' rule: not the meta controller's bus), and the patch's one
    inlet and one outlet of that type (`splice_refusal`); else the words why not."""
    why = _cable_ends(edit, cable)[2]
    if why is not None:
        return why
    return splice_refusal(name, ports, getattr(cable, "type", IMAGE) or IMAGE)


NO_DEVICE_LIST = "no meta controller here: {roles} not added"
WAITS_FOR = "waits for "    # a spawn's rows the meta controller lacks (`devices.want_words`')
SHEET_UP = "{n} control{s} the loadable patch already uses: the sheet asks which keeps each"
SHEET_DEVICES_UP = ("{n} device{s} set up differently on this Mac: the sheet asks "
                    "which keeps each")
SPAWN_CANCELLED = "spawn of {name} cancelled: nothing landed"


@dataclass
class SpawnPlan:
    """A patch read for a spawn over the loadable patch as it stands: its
    `landing` (`patches.spawn`), the picture cable it splices into (`splice`,
    its two ends; None: none), its group's `name`, and the device members this
    Mac has set up differently (`differ`, `device_differs`). It asks
    (`asks`) when a control row collides or a device differs."""

    landing: Any
    splice: tuple[str, str] | None
    name: str
    differ: dict[str, tuple[dict, dict]]

    @property
    def asks(self) -> bool:
        return bool(self.landing.conflicts or self.differ)

    def sides(self) -> dict:
        """The answers before a person gives any: every control row the
        patch's, every device as this Mac has it."""
        return {**dict.fromkeys(range(len(self.landing.conflicts)), PATCH_SIDE),
                **dict.fromkeys(self.differ, LOADABLE_SIDE)}

    def up_words(self) -> str:
        """What the head says while the question is open."""
        k, n = len(self.landing.conflicts), len(self.differ)
        return (SHEET_UP.format(n=k, s="" if k == 1 else "s") if k
                else SHEET_DEVICES_UP.format(n=n, s="" if n == 1 else "s"))


def conflict_words(c, glyph=None) -> tuple[str, str, str]:
    """A conflict as the spawn's question says it (`patches.Conflict`): (what
    is contested, the patch's side, the loadable patch's side) — "K1", then
    ``acid.2.speed`` and ``shape.1.bright``; a param a performer owns, then
    each side's source in words. `glyph(source)`: a desk's name for a MIDI
    source ("K1"), as the wants say it."""
    def named(src: str) -> str | None:
        return glyph(src) if glyph is not None and Binding(src, "").is_midi else None
    if c.kind == "target":
        return (c.control_or_source, row_words(c.patch_target, named),
                row_words(c.host_target, named))
    return row_words(c.control_or_source, named), c.patch_target, c.host_target


def device_differs(store, landing) -> dict[str, tuple[dict, dict]]:
    """The landing's device members the device set (`store`, a
    `detected.DeviceSet`) holds set up differently in a field the group's setup can be
    taken for (`patches.DevicePlan.offered`); {} with no device set."""
    if store is None or not landing.devices:
        return {}
    return patches.device_plan(landing.devices, store.raw).offered


def spawn_plan(edit: Edit, slug: str, at: tuple[float, float], splice=None,
               store=None) -> SpawnPlan | str:
    """Patch `slug` read from the loaded patch's library (`Library.read_patch`)
    and laid over the loadable patch as `edit` sees it (`patches.spawn` over a
    `patches.Host` of the live parts, its layout placed at `at`, layout
    units), with `splice` (a picture cable, `splice_target`) checked and the
    device members `store` lists set up differently found. Changes nothing.
    The plan, or the words why not."""
    pre = edit.loaded_patch
    lib = getattr(pre, "lib", None)
    if lib is None or pre is None or edit.graph is None or edit.table is None:
        return NO_LIBRARY
    from . import library as libmod
    try:
        doc = lib.read_patch(slug)
    except libmod.LibraryError as err:
        return str(err)
    path = lib.path_of(libmod.PATCHES, slug)
    stem = path.name[:-5] if path is not None else patches.slug(str(doc.get("name") or slug))
    host = patches.Host.of(edit.graph.spec, edit.table, pre.banks())
    landing = patches.spawn(doc, host, (float(at[0]), float(at[1])), patch=stem)
    if landing.refusal is not None:
        return landing.refusal
    name = landing.group.get("name") or stem
    ends = None
    if splice is not None:
        why = splice_target(edit, splice, name, landing.ports)
        if why is not None:
            return why
        ends = (str(splice[0]), str(splice[1]))
    return SpawnPlan(landing, ends, name, device_differs(store, landing))


NO_META_FOR = "no meta controller here: {ids} not landed"


# DEBT: spawn-device-fields-beyond-an-analyzers
def land_spawn_devices(registry, landing, sides=None) -> str:
    """A group's older `devices` key landed (`patches.device_plan` against the
    device set's entries): each new role handed to `detected.DeviceSet.hold` (an
    analyzer goes into the meta controller; any other kind is detection's, so only
    its role is taken) and the registry relisted once (`DeviceRegistry.relist`);
    a role listed already is used, not copied. One set up differently keeps
    this Mac's, unless `sides` (role → ``"patch"`` / ``"preset"``, the
    question's) answers the group's: its own fields then replace the analyzer's
    (`detected.DeviceSet.update`). What to say ("" for a patch with none). The devices
    land whatever the patch then does: removing a group leaves its devices
    too."""
    if not landing.devices:
        return ""
    store = getattr(registry, "store", None)
    if registry is None or store is None:
        return NO_DEVICE_LIST.format(roles=", ".join(e["role"] for e in landing.devices))
    plan = patches.device_plan(landing.devices, store.raw)
    for entry in plan.add:
        store.hold(entry)
    taken = []
    for role in plan.offered:
        if (sides or {}).get(role) != PATCH_SIDE:
            continue
        before = next(dict(e) for e in store.raw if e.get("role") == role)
        store.update(role, **plan.fields(role))
        if next(e for e in store.raw if e.get("role") == role) != before:
            taken.append(role)
    if plan.add or taken:
        registry.relist()
    return plan.words_for(taken)


def land_spawn_meta(edit: Edit, landing) -> str:
    """A landing's meta members into the meta controller (`groupmeta.land`), a
    step of its own on the meta controller's stack: what to say ("" for a group
    with none). An analyzer the meta controller had is replaced, and said."""
    if not landing.analyzers:
        return ""
    lib = getattr(edit.loaded_patch, "lib", None)
    if getattr(lib, "meta_state", None) is None:
        return NO_META_FOR.format(ids=", ".join(landing.analyzers))
    patch = str(landing.group.get("patch") or "")
    undo.push_meta(f"spawn {landing.group.get('name') or patch}'s analyzers", load=True)
    undo.link_newest(undo.watching(edit.reg), undo.meta_stack())
    replaced = groupmeta.land(lib, patch, landing.analyzers, name=landing.group.get("name"))
    ids = ", ".join(landing.analyzers)
    return f"{ids} in the meta controller" + (f" ({', '.join(replaced)} replaced)" if replaced else "")


def spawn_wants(table, registry, landing, choices=None) -> list[str]:
    """The patch's wants the meta controller lacks, one line per device role
    (the words over the landing's rows): "apc40 (lost): K1", "leap (not set up
    on this Mac): right hand y". `table`: the loadable patch's (its profile
    and its primary role). With `choices` (conflict index → ``"patch"`` /
    ``"preset"``), a row the loadable patch kept is not the patch's and waits
    for nothing."""
    from types import SimpleNamespace

    from . import devices
    kept = [(c.kind == "desk", dict(c.row)) for k, c in enumerate(landing.conflicts)
            if (choices or {}).get(k) == LOADABLE_SIDE]
    rows = [Binding.from_json(dict(r)) for r in landing.routes
            if (False, dict(r)) not in kept]
    rows += [Binding.from_json({**dict(r), "layer": "preset"}) for r in landing.desk
             if (True, dict(r)) not in kept]
    mods = []
    for d in landing.modifiers:
        try:
            mods.append(modmod.Modifier.from_json(dict(d)))
        except (ValueError, TypeError):
            continue
    rows_only = SimpleNamespace(bindings=rows, modifiers=tuple(mods),
                                profile=getattr(table, "profile", "apc40"),
                                primary_role=getattr(table, "primary_role", lambda: ""))
    return devices.want_lines(devices.wants(rows_only, registry))


def land_spawn(edit: Edit, registry, plan: SpawnPlan, choices: Mapping) -> str | None:
    """Land `plan` with the answers `choices` (conflict index or device role →
    ``"patch"`` / ``"preset"``): its devices into the device set
    first (`land_spawn_devices`), then `Edit.spawn` / `Edit.splice`, one undo
    step through the doors. The refusal, or None; what landed is
    `edit.said`, with what its devices did and what its rows wait for
    ("…; waits for leap (not set up on this Mac): right hand y")."""
    sides = {k: v for k, v in choices.items() if isinstance(k, str)}
    rows = {k: v for k, v in choices.items() if isinstance(k, int)}
    refused = groupmeta.refusals(plan.landing.analyzers) if plan.landing.analyzers else []
    if refused:
        return f"{plan.landing.group.get('name')}: " + "; ".join(refused)
    devices = land_spawn_devices(registry, plan.landing, sides)
    why = edit.spawn(plan.landing, rows, splice=plan.splice)
    if why is None and not edit.dry:
        meta = land_spawn_meta(edit, plan.landing)
        devices = "; ".join(w for w in (devices, meta) if w)
    if why is None and devices:
        edit.said = f"{edit.said}; {devices}" if edit.said else devices
    if why is None and edit.said and not edit.dry:
        waits = spawn_wants(edit.table, registry, plan.landing, rows)
        if waits:
            edit.said = f"{edit.said}; {WAITS_FOR}" + " · ".join(waits)
    return why


def spawn_nodes(plan: SpawnPlan) -> list[str]:
    """Every canvas node a landed spawn made, the ones its patch saved a
    place for too."""
    return list(dict.fromkeys([*plan.landing.group.get("nodes", ()), *plan.landing.layout]))


def onto_refusal(edit: Edit, cable) -> str | None:
    """Why no node may go onto `cable` (the meta controller's bus, no picture cable:
    `_cable_ends`' rule), or None."""
    return _cable_ends(edit, cable)[2]


def _splice(doc: dict, s: str, d: str, into: str, out: str) -> None:
    """A patch onto the cable `s → d` in section `doc`, as
    `_onto` puts one node there — `s → into` (the patch's inlet, a member
    port), `out → d` (its outlet, a member) — whatever went into `d` before
    (the wire into its port) replaced."""
    wires = doc.get("wires", [])
    if rgraph.is_many_port(d):
        kept = [x for x in wires if (x["from"], x["to"]) != (s, d)]
    else:
        kept = [x for x in wires if x["to"] != d]
    doc["wires"] = kept + [{"from": s, "to": into}, {"from": out, "to": d}]


def _cable_ends(edit: Edit, cable) -> tuple[str | None, str | None, str | None]:
    """A picture cable as the section names it: (`src`, `dst port`, None),
    or (None, None, why not). `cable` is a `VCable` (its wire, else its
    pins) or its two ends — canvas pins, or the section's names."""
    if isinstance(cable, VCable) and isinstance(cable.ref, rgraph.Wire):
        s, d = cable.ref.src, cable.ref.dst
    else:
        a, b = (cable.src_port, cable.dst_port) if isinstance(cable, VCable) else cable
        s, why = spec_name(a, edit.render)
        if s is None:
            return None, None, why
        d, why = spec_name(b, edit.render)
        if d is None:
            return None, None, why
    if _bus_source(s):                      # the meta controller's, not the loadable patch's
        return None, None, BUS_NO_EFFECT.format(wire=f"{s} → {d}")
    if kind_of(d) is not None:
        return None, None, f"{d} is a node, not a port: a wire goes into {rgraph.WIRED_TO_WORDS}"
    w = rgraph.Wire(s, d)
    if (_takes(kind_of(w.node), w.node).get(w.port) != IMAGE or _makes(kind_of(s), s) != IMAGE
            or rgraph.pin_node(s) is not None or w.port == rgraph.DEPTH_PORT):
        # (nor the scene's depth — a depth, not a picture)
        return None, None, NO_PICTURE_CABLE.format(wire=w)
    return s, d, None


def _new_node(edit: Edit, spec, doc: dict, kind: str, file: str | None = None,
              **settings) -> tuple[str, str] | str:
    """A new node of `kind` appended to `doc["nodes"]`, unwired: (its name,
    what adding it says) — or why not, in words (no such effect file)."""
    if kind in NUMBERED_ADDS:
        held = [rgraph.split_instance(n)[1] for n in _named(doc) if kind_of(n) == kind]
        at = (rgraph.ShapeAt if kind == SHAPE_KIND else rgraph.PatternAt)(
            max(held, default=0) + 1)
        doc["nodes"].append(at.to_json())
        return at.name, f"{label_of(at.name)} added: {ADDED[kind].format(name=at.name)}"
    if kind == "channel":
        c = next_channel(doc)
        if c is None:
            return CHANNELS_FULL
        ch = rgraph.ChannelAt(c)
        doc["nodes"].append(ch.to_json())
        return ch.name, CHANNEL_ADDED.format(name=ch.name)
    if kind == "scene":
        sc = rgraph.SceneAt(next_scene(doc))
        doc["nodes"].append(sc.to_json())
        if sc.n == 1:
            return sc.name, f"{label_of('scene')} added: {ADDED['scene']}"
        seen = _seen_copied(doc, sc.name)
        return sc.name, SCENE_ADDED.format(name=sc.name, seen=", ".join(seen) or "nothing yet")
    if kind == "effect":
        files = edit.graph.files() if hasattr(edit.graph, "files") else None
        if not file or (files is not None and file not in files):
            return f"no {file} effect in this build"
        n = _new_instance(spec, file)
        doc["nodes"].append(_effect_entry(file, n))
        name = rgraph.instance_name(file, n)
        return name, f"{name} added: its params are fx.{name}.*"
    if kind == "switch":
        sw = rgraph.SwitchAt(_next(spec, "switch"))
        doc["nodes"].append(sw.to_json())
        return sw.name, (f"{sw.name} added: wire pictures into in1 … in8, pick one with "
                         f"{sw.name}.select")
    if kind == "composite":
        c = rgraph.CompositeAt(_next(spec, "composite"), settings.get("blend", "over"))
        doc["nodes"].append(c.to_json())
        return c.name, f"{c.name} added: wire its under and over"
    if kind in ("delay", "resize"):
        at = (rgraph.DelayAt if kind == "delay" else rgraph.ResizeAt)(_next(spec, kind))
        doc["nodes"].append(at.to_json())
        how = ("its picture is that one, a frame late" if kind == "delay"
               else f"it makes it at {at.name}.size")
        return at.name, f"{at.name} added: wire a picture into {at.name}.image — {how}"
    if kind in ADD_SAID:
        at = {"matte": rgraph.MatteAt, "cut": rgraph.CutAt,
              "segment": rgraph.SegmentAt, "cloud": rgraph.CloudAt,
              "handmask": rgraph.HandMaskAt, "camera": rgraph.CameraAt,
              "bodymask": rgraph.BodyMaskAt,
              INSTANCES_KIND: rgraph.InstancesAt}[kind](_next(spec, kind))
        doc["nodes"].append(at.to_json())
        return at.name, ADD_SAID[kind].format(name=at.name)
    return f"no node kind {kind!r}: the picker adds what its groups list"


def cloud_devices(edit: Edit) -> list[str]:
    """The roles a cloud node's device ▸ offers: the registry's cloud
    devices (`graph.cloud_roles` of the renderer's `cloud_source`), listed,
    open or not; none without a renderer. (The renderer is the graph
    section's, `GraphSection.renderer`: `edit.render` is its last graph.)"""
    r = getattr(edit.graph, "renderer", None)
    return list(rgraph.cloud_roles(getattr(r, "cloud_source", None)))


def cloud_device(edit: Edit, name: str) -> str:
    """The role cloud node `name` names ("" none, or no such node)."""
    spec = getattr(edit.graph, "spec", None)
    return next((str(c.device or "") for c in (getattr(spec, "clouds", None) or ())
                 if c.name == name), "")


def cloud_device_choices(edit: Edit, name: str) -> tuple[list[str], int]:
    """Cloud node `name`'s device as a pick: the roles to offer and the index
    of the one it names. `cloud_devices`, then a role the node names that
    the registry does not have (kept, so the pick shows what the patch says),
    then "" (none), always last."""
    now = cloud_device(edit, name)
    roles = cloud_devices(edit)
    if now and now not in roles:
        roles.append(now)
    roles.append("")
    return roles, roles.index(now)


def set_cloud_device(edit: Edit, name: str, device: str) -> str | None:
    """Cloud node `name`'s entry names `device` (a role, "" none), by hand, as
    a channel node names its channel; one undo step. Nothing is picked when a device connects; a role the
    registry does not have is kept, and the node says so (`graph.cloud_said`)."""
    doc = _doc(edit)
    nodes = doc.get("nodes", [])
    at = next((i for i, e in enumerate(nodes) if e.get("kind") == "cloud"
               and _node_name(e) == name), None)
    if at is None:
        return CLOUD_NO_SUCH.format(cloud=name)
    entry = {**nodes[at], rgraph.CLOUD_DEVICE_KEY: str(device or "")}
    if not device:
        entry.pop(rgraph.CLOUD_DEVICE_KEY)
    doc["nodes"] = [*nodes[:at], entry, *nodes[at + 1:]]
    said = CLOUD_DEVICE_SAID.format(cloud=name, device=device or "no device")
    return _land(edit, doc, f"device {name}", said)


def set_cloud_crop(edit: Edit, name: str, quads) -> str | None:
    """Cloud node `name`'s crop quads are `quads` (`crops.CropQuad`s, none:
    no crop), the patch's, one undo step: the device the node names applies
    them while the patch is on air (`graph.cloud_crops`)."""
    doc = _doc(edit)
    nodes = doc.get("nodes", [])
    at = next((i for i, e in enumerate(nodes) if e.get("kind") == "cloud"
               and _node_name(e) == name), None)
    if at is None:
        return CLOUD_NO_SUCH.format(cloud=name)
    entry = {k: v for k, v in nodes[at].items() if k != rgraph.CLOUD_CROP_KEY}
    if quads:
        entry[rgraph.CLOUD_CROP_KEY] = [crops.row_of(q) for q in quads]
    doc["nodes"] = [*nodes[:at], entry, *nodes[at + 1:]]
    return _land(edit, doc, f"crop {name}", CLOUD_CROP_SAID.format(cloud=name, n=len(quads)))


def render_insert(edit: Edit, cable, kind: str, file: str | None = None,
                  inlet: str | None = None) -> str | None:
    """A cable's insert ▸: a new node of `kind` (an effect `file`) made and spliced into
    picture cable `cable` in one landing — the cable's picture into its
    inlet (`inlet`, the one chosen of several: a composite's `under` or
    `over`, a switch's `in1` …; asked, never guessed), its picture on into
    the port the cable fed. An effect is switched on in the same step."""
    s, d, why = _cable_ends(edit, cable)
    if why is not None:
        return why
    if kind == "channel":
        return CHANNEL_INSERT
    if kind not in INSERT_PORTS:
        return NOT_INSERTABLE.format(kind=kind)
    ins = INSERT_PORTS[kind][0]
    if len(ins) > 1 and inlet is None:
        return PICK_INLET.format(name=kind, ports=choices_words(ins), src=s)
    if inlet is not None and inlet not in ins:
        return NOT_AN_INLET.format(name=kind, port=inlet, ports=ports_words(ins))
    spec = _spec(edit)
    doc = _with_frame(_doc(edit))
    got = _new_node(edit, spec, doc, kind, file)
    if isinstance(got, str):
        return got
    name = got[0]
    _onto(doc, s, d, name, inlet)
    why = _land(edit, doc, f"insert {name} into {s} → {d}",
                _said_onto(doc, name, s, d, inlet, (), moved=False))
    if why is None:
        edit.added = name
        if kind == "effect":
            _switch_on(edit, name)                  # shown on the first gesture
    return why


def render_place(edit: Edit, cable, name: str, inlet: str | None = None) -> str | None:
    """Node `name` (any picture node: `INSERT_PORTS`) onto picture cable
    `cable`, one landing: out of where it sits (`_lift`: its chain closed
    over it), then the cable's picture into its inlet (`inlet` of several,
    asked: `PICK_INLET`) and its picture on into the port the cable fed
    (`_onto`); a source (a channel) takes the cable over. A kind that
    never splices is refused in its own words (`drop_refusal`)."""
    s, d, why = _cable_ends(edit, cable)
    if why is not None:
        return why
    nm, why = spec_name(name, edit.render)
    if nm is None:
        return why
    why = drop_refusal(nm)
    if why is not None:
        return why
    ins, _ = insert_ports(nm)
    short = [p.rpartition(".")[2] for p in ins]
    if len(ins) > 1 and inlet is None:
        return PICK_INLET.format(name=nm, ports=choices_words(short), src=s)
    if inlet is not None and inlet not in short:
        return NOT_AN_INLET.format(name=nm, port=inlet, ports=ports_words(short))
    if canvas_node(s) == nm or canvas_node(rgraph.Wire(s, d).node) == nm:
        return ON_CABLE_ALREADY.format(name=nm)
    doc = _doc(edit)
    lost = _lift(doc, nm)
    _onto(doc, s, d, nm, inlet)
    return _land(edit, doc, f"move {nm} onto {s} → {d}",
                 _said_onto(doc, nm, s, d, inlet, lost, moved=True))


def _drop_members(groups: list[dict], g: dict, cids: set[str]) -> bool:
    """Canvas ids `cids` off group `g`; a group emptied goes. Returns whether it
    went (`Edit.group`, `leave_groups`)."""
    g["nodes"] = [cid for cid in g["nodes"] if cid not in cids]
    if g["nodes"] or g.get("devices"):      # (a group of devices alone stands)
        return False
    groups.remove(g)
    return True


def _take_out(doc: dict, names: set[str]) -> list[dict]:
    """Nodes `names` out of section `doc`: their entries, every wire touching
    them. Returns the wires that went."""
    doc["nodes"] = [e for e in doc.get("nodes", []) if _node_name(e) not in names]
    gone = [x for x in doc.get("wires", []) if _touches(x, names)]
    doc["wires"] = [x for x in doc.get("wires", []) if not _touches(x, names)]
    return gone


# ---- an effect's slots ----

def _slot_entry(doc: dict, effect: str) -> dict:
    """Effect instance `effect`'s entry in section `doc`, added when only its wires named it — the entry its `slots` is said on."""
    file, n = rgraph.split_instance(effect)
    for e in doc.get("nodes", []):
        if _entry_name(e) == effect:
            return e
    e = _effect_entry(file, n)
    doc["nodes"].append(e)
    return e


def _slots_in(doc: dict, effect: str) -> int:
    e = next((e for e in doc.get("nodes", []) if _entry_name(e) == effect), None)
    k = e.get("slots", 1) if e is not None else 1
    return k if isinstance(k, int) and not isinstance(k, bool) else 1


def drop_slots(doc: dict, names: Iterable[str],
               keyed: dict[str, str] | None = None) -> list[str]:
    """Slots `names` (`acid.1.slot.2` …) out of section `doc`: each
    lifted (`_lift`: what fed its picture goes on to what it fed), its other
    wires gone, and each effect's later slots numbered down to close the gap
    (`acid.1.slot.3` is `acid.1.slot.2` now, its wires and its key with it), its
    entry's `slots` one down per slot gone. `keyed`, when given, gets each
    keyed slot's old name → new (its knobs to move: `params.rename_keys`).
    Returns the ports left fed by nothing."""
    lost: list[str] = []
    by_effect: dict[str, list[int]] = {}
    for name in names:
        got = rgraph.slot_of(name)
        if got is not None:
            by_effect.setdefault(got[0], []).append(got[1])
    for effect, ks in by_effect.items():
        have = _slots_in(doc, effect)
        for k in sorted(set(ks), reverse=True):
            if k > have:
                continue
            name = rgraph.slot_name(effect, k)
            lost += _lift(doc, name)
            doc["wires"] = [x for x in doc.get("wires", []) if not _touches(x, {name})]
            # the later slots one down, their wires with them
            ren = {rgraph.slot_name(effect, j): rgraph.slot_name(effect, j - 1)
                   for j in range(k + 1, have + 1)}
            for x in doc.get("wires", []):
                if x["from"] in ren:
                    x["from"] = ren[x["from"]]
                node, _, port = x["to"].rpartition(".")
                if node in ren:
                    x["to"] = f"{ren[node]}.{port}"
            if isinstance(doc.get(rgraph.KEYS_KEY), list):
                if keyed is not None:
                    keyed.update({o: n for o, n in ren.items() if o in doc[rgraph.KEYS_KEY]})
                doc[rgraph.KEYS_KEY] = [ren.get(n, n) for n in doc[rgraph.KEYS_KEY]
                                        if n != name]
            have -= 1
            e = _slot_entry(doc, effect)
            if have > 1:
                e["slots"] = have
                continue
            e.pop("slots", None)
            if set(e) == {"kind", "file"} and any(
                    effect in (canvas_node(x["from"]), canvas_node(x["to"].rpartition(".")[0]))
                    for x in doc.get("wires", [])):
                # (an instance 1 its wires name needs no entry: the one its
                # slots were said on goes with the last of them, so a slot
                # added and taken off leaves the section as it was)
                doc["nodes"] = [x for x in doc["nodes"] if x is not e]
    return lost


def add_slot(edit: Edit, effect: str) -> str | None:
    """One more slot on effect instance `effect` (the picker's
    "slot on ▸" and an effect's menu; ⌘V of a copied effect): its entry's
    `slots` one up, the new slot unwired — `acid.1.slot.2.image` in,
    `acid.1.slot.2` out, the same knobs. One undo step. Refused in words: no
    such instance in the section, or `graph.MAX_SLOTS` already."""
    spec = _spec(edit)
    if not effect or effect not in _instances(spec):
        return NO_SUCH_EFFECT.format(of=effect)
    doc = _with_frame(_doc(edit))
    k = _slots_in(doc, effect) + 1
    if k > rgraph.MAX_SLOTS:
        return SLOTS_FULL.format(of=effect, most=rgraph.MAX_SLOTS)
    _slot_entry(doc, effect)["slots"] = k
    edit.placed = ()
    edit.added = ""            # (no new node: the effect's own stays where it is)
    name = rgraph.slot_name(effect, k)
    return _land(edit, doc, f"add {name}",
                 SLOT_ADDED.format(label=label_of(effect), k=k, name=name))


def drop_slot(edit: Edit, slot: str) -> str | None:
    """Slot `slot` (`acid.1.slot.2`) off its effect (an effect's menu):
    `drop_slots`, one undo step. Slot 1 is the effect itself (deleting it
    is the node's delete)."""
    got = rgraph.slot_of(slot)
    if got is None:
        return f"{slot}: no slot of an effect (slot 1 is the effect: delete the node)"
    doc = _doc(edit)
    if got[1] > _slots_in(doc, got[0]):
        return f"{slot}: {got[0]} has no slot {got[1]}"
    ends = [n for x in doc.get("wires", []) for n in (x["from"], x["to"].rpartition(".")[0])]
    keyed: dict[str, str] = {}
    lost = drop_slots(doc, [slot], keyed)
    _keep_declared(doc, [n for n in ends if rgraph.effect_of(n) != got[0]])
    said = SLOT_DROPPED.format(label=label_of(got[0]), k=got[1])
    if lost:
        said += f"; {', '.join(lost)} fed by nothing now"
    # (the registry the section declares its knobs in: the landed graph's)
    reg = getattr(edit, "reg", None) or getattr(getattr(edit, "graph", None), "reg", None)
    if keyed and reg is not None and not getattr(edit, "dry", False):
        # (a keyed later slot keeps its black-is-clear values under its new
        # name — moved only once the section is known to land: a refused
        # removal, or one only asked, leaves every key as it was)
        why = _land(edit, doc, f"remove {slot}", said, dry=True)
        if why is not None:
            return why
        rename_keys(reg, keyed)
    return _land(edit, doc, f"remove {slot}", said)


def render_drop(edit: Edit, node: str) -> str | None:
    """Any node of the section goes — its entry and every wire
    touching it, one undo step (an effect and its slots lifted first, so the
    chain closes over it; a hands node with its guide, its
    params kept in the registry; an effect with its slots). A window
    is the meta controller's: its wires go, and it shows its ground (`OUTPUT_UNWIRED`,
    said, no refusal; with none, `NOTHING_TO_DELETE`); All outputs the
    same. The camera is the look's one (`spec_name`)."""
    name, why = spec_name(node, edit.render)
    if name is None:
        return why
    kind = kind_of(name)
    doc = _doc(edit)
    slots = getattr(edit, "slots", ())
    if kind == rgraph.CANVAS:
        wires = doc.get("wires", [])
        left = [x for x in wires if x["to"].rpartition(".")[0] != name]
        if len(left) == len(wires):
            edit.said = NOTHING_TO_DELETE.format(what="the Canvas")
            return None
        doc["wires"] = left
        _keep_declared(doc, [x["from"] for x in wires if x not in left])
        return _land(edit, doc, f"unwire {name}", CANVAS_UNWIRED)
    if kind in ("output", rgraph.ALL_OUTPUTS):
        said = (ALL_UNWIRED if kind == rgraph.ALL_OUTPUTS
                else OUTPUT_UNWIRED.format(label=label_of(name, slots)))
        wires = doc.get("wires", [])
        left = [x for x in wires if x["to"].rpartition(".")[0] != name]
        # a window's bus cables are wires into it too — cut
        # with the rest, in the same step, so it shows its ground
        # (only the drawn ones: a bus cable into a port the loadable patch wires
        # itself is not drawn, and stays as it is)
        bus_cuts = _bus_cuts(edit)
        owned = {x["to"] for x in wires}
        bus = [] if kind == rgraph.ALL_OUTPUTS or getattr(edit, "loaded_patch", None) is None else [
            w for w in bus_cuts.present(rgraph.bus_wire(int(name.partition(".")[2]), p)
                                   for p in rgraph.BUS_PORTS) if w.dst not in owned]
        if len(left) == len(wires) and not bus:     # (say nothing was done)
            edit.said = NOTHING_TO_DELETE.format(
                what="All outputs" if kind == rgraph.ALL_OUTPUTS
                else f"output {name.partition('.')[2]}")
            return None
        doc["wires"] = left
        _keep_declared(doc, [x["from"] for x in wires if x not in left])
        for w in bus:
            bus_cuts = bus_cuts.cutting(w)
        return _land(edit, doc, f"unwire {name}", said, bus_cuts=bus_cuts if bus else None)
    if kind == "slot":
        return drop_slot(edit, name)          # a slot's pin is its effect's
    label = label_of(name, slots)
    before = copy.deepcopy(doc)
    names = {name}
    if kind == "hands":
        names |= {f"{name}.guide"}
    # an effect's slots go with it (they are its node), in the
    # same landing — each lifted, so its chain closes over it too
    mine = ([rgraph.slot_name(name, k) for k in range(2, _slots_in(doc, name) + 1)]
            if kind == "effect" else [])
    for x in ([name, *mine] if kind == "effect" else ()):
        _lift(doc, x)                     # (the node lifts its slot 1, its primary picture)
    if kind != "effect" and insert_ports(name) is not None and insert_ports(name)[0]:
        _lift(doc, name)                  # any other picture node with an inlet: the chain closes over it
    names |= set(mine)
    if kind == "effect":
        names.add(rgraph.slot_name(name, 1))
    gone = _take_out(doc, names)
    # (a node keyed black is clear is dropped from the keys with the node)
    keys = [k for k in doc.get(rgraph.KEYS_KEY, []) if k not in names]
    if keys:
        doc[rgraph.KEYS_KEY] = keys
    else:
        doc.pop(rgraph.KEYS_KEY, None)
    if doc == before:
        return f"{label} is not in the patch's graph"
    _keep_declared(doc, [n for x in gone for n in (x["from"], x["to"].rpartition(".")[0])
                         if n not in names])
    also = ("" if not mine else ", and its slot 2" if len(mine) == 1
            else f", and its slots 2 … {len(mine) + 1}")
    if kind == "channel":
        # its bin and values go with it (`Channels.hold`); undo brings both
        fed = dict.fromkeys(label_of(x["to"].rpartition(".")[0], slots)
                            for x in gone if x["from"] == name)
        also += f" with its bin; {', '.join(fed)} lost its picture" if fed else " with its bin"
    return _land(edit, doc, f"delete {name}", f"{label} deleted{also}")


# where the hands are drawn is a wire, never a setting of the hands node
HANDS_INTO_IS_A_WIRE = ("{hands} into: the hands go into the scene by a wire — "
                        "wire {hands} into scene.geometry")
HANDS_DRAW_IS_A_PARAM = "{hands}: solid or lines is its own control, {hands}.draw"


def render_set(edit: Edit, node: str, **settings) -> str | None:
    name, why = spec_name(node, edit.render)
    if name is None:
        return why
    kind = kind_of(name)
    doc = _doc(edit)
    if kind in ("hands", "guide"):
        hands = name if kind == "hands" else rgraph.hands_of(name)
        if "into" in settings:
            return HANDS_INTO_IS_A_WIRE.format(hands=hands)
        # (solid or lines is the node's param, `hands.<n>.draw`)
        return HANDS_DRAW_IS_A_PARAM.format(hands=hands)
    if kind == "composite":
        _, n = rgraph.split_instance(name)
        blend = settings.get("blend", "over")
        for e in doc["nodes"]:
            if e.get("kind") == "composite" and e.get("instance", 1) == n:
                e.pop("blend", None)
                if blend != "over":
                    e["blend"] = blend
                return _land(edit, doc, f"{name} {blend}", f"{name} laid {blend}")
        return f"no {name} node in this graph"
    return f"{name} has no setting here"


KEY_ON_SAID = "{label}: black is clear"
KEY_OFF_SAID = "{label}: opaque again"
KEY_NO_PICTURE = "{name} makes no picture: nothing to make clear"


def keyable(name: str | None) -> bool:
    """Whether graph node `name` makes a picture a key can clear:
    any node whose output is a picture but a window, All outputs, or a pin
    (a segment's `fg`: its node is keyed through the pin's picture); an
    effect node by its slot 1's picture (`graph.picture_of`)."""
    if not name:
        return False
    kind = kind_of(rgraph.picture_of(name))
    return (kind is not None and kind not in (rgraph.ALL_OUTPUTS, "output")
            and _makes(kind) == IMAGE)


def keyed(edit: Edit, name: str) -> bool:
    """Whether the section keys node `name` (black is clear)."""
    spec = _spec(edit)
    return spec is not None and rgraph.picture_of(name) in getattr(spec, "keys", ())


def render_key(edit: Edit, node: str, on: bool) -> str | None:
    """Black is clear on canvas node `node` (`render:<name>` or the
    name), or off — its name into or out of the section's `"keys"`, one undo
    step (`_land`). A node that makes no picture is refused in words."""
    name, why = spec_name(node, edit.render)
    if name is None:
        return why
    if not keyable(name):
        return KEY_NO_PICTURE.format(name=name)
    name = rgraph.picture_of(name)              # (an effect keys its slot 1's picture)
    doc = _doc(edit)
    keys = set(doc.get(rgraph.KEYS_KEY, ()))
    if on:
        keys.add(name)
    else:
        keys.discard(name)
    if keys:
        doc[rgraph.KEYS_KEY] = sorted(keys)
    else:
        doc.pop(rgraph.KEYS_KEY, None)
    said = (KEY_ON_SAID if on else KEY_OFF_SAID).format(label=label_of(name))
    return _land(edit, doc, f"{name} {'clear' if on else 'opaque'}", said)


# ---- the OUTPUT and LOOKBACK pages as views of the wires.
# A page sets a picture port (a window's, All outputs', the look-back's
# capture) — a GRAPH edit through `_land`: one undo step, GRAPH's
# refusals, and the frame in its canonical wire order, so an edit put back
# leaves the frame as it was. The mute is the window's, never written here.

AS_ALL = "as All outputs"      # a window's picture port by the meta controller's bus cable
NOTHING = "nothing"            # a window's: `ground` wired; All outputs', the capture: no wire
# the order a page lists the graph's pictures in, by kind: what brings a
# picture in, then what draws one, then what works on one
PICTURE_ORDER: dict[str, int] = {
    "channel": 0, "pattern": 0, "switch": 0, "delay": 0,
    "scene": 1, "guide": 1,
    "effect": 2, "slot": 2, "composite": 2, "resize": 2,
}
def page_spec(spec):
    """The wired frame a page reads: `spec` itself; with no loadable
    patch landed, the frame a GRAPH edit starts from (`_frame_doc`) read
    — None if it will not read."""
    if spec is not None:
        return spec
    try:
        return rgraph.read_graph(_with_frame(copy.deepcopy(_frame_doc(spec))))
    except rgraph.GraphError:
        return None


def picture_sources(spec) -> list[str]:
    """Every picture-making node section `spec` reaches or declares
    (`frame_names`: its entries and its wires' ends), in `PICTURE_ORDER`
    and section order within one rank: what
    a page's picture combo may offer. No geometry, no window,
    no `ground` (the combo's "nothing" says that). An effect by its
    slots, each its own picture, in order. No field maker (a field is no
    picture to pick)."""
    names = [x for n in frame_names(spec) if kind_of(n) in PICTURE_ORDER
             for x in (slot_names(spec, n) if kind_of(n) == "effect" else (n,))
             if _makes(kind_of(x), x) == IMAGE]
    return sorted(names, key=lambda n: PICTURE_ORDER[kind_of(rgraph.effect_of(n))])


def _window(port: str) -> int | None:
    """The window `port` is the picture port of (`output.2.image` → 2), or
    None (All outputs', the capture)."""
    head, _, rest = port.partition(".")
    n, _, p = rest.partition(".")
    return int(n) if head == "output" and n.isdigit() and p == "image" else None


def picture_choices(spec, port: str, reg=None) -> list[str]:
    """A picture combo's items for `port`: a window's "as All outputs",
    "nothing" and `picture_sources`; All outputs' and the capture's
    "nothing" and the sources. On an output's port (a window's, All
    outputs') with `reg` to ask, every channel with a source in its bin
    (`channel_bins`) too, though nothing wires it yet — after the graph's
    own, by label — so "this channel on this window" is one pick."""
    head = [AS_ALL, NOTHING] if _window(port) is not None else [NOTHING]
    got = picture_sources(spec)
    if reg is not None and (_window(port) is not None or port == f"{rgraph.ALL_OUTPUTS}.image"):
        filled = [f"channel.{c}" for c in channel_bins(reg)]
        got += sorted((c for c in filled if c not in got), key=label_of)
    return [*head, *got]


def _into(spec, dst: str) -> str | None:
    return next((w.src for w in (spec.wires if spec is not None else ()) if w.dst == dst), None)


def overlay_groups(edit: Edit) -> frozenset[str]:
    """The composites of the loaded patch's hands overlay groups
    (`graph.overlay_composites`); none with no loadable patch."""
    return overlay_composites(edit._groups())


def picture_port(spec, port: str, groups: frozenset[str] = frozenset()) -> str:
    """The port a pick for `port` lands in: `port` itself, or, where a hands
    overlay group lays hands over its picture (`groups`, its composites:
    `graph.overlays`), the `under` of the group's composite nearest the
    picture — the group's `under` cable: a pick changes what the hands are
    over. A window fed by its bus cable has no picture of its own to pick
    under: a pick for it is its own wire, without All outputs' hands."""
    passed = (rgraph.overlays(spec.all_wires(), _into(spec, port), groups)[1]
              if spec is not None else ())
    return f"{passed[-1]}.under" if passed else port


def picture_now(spec, port: str, bus_cuts=None, groups: frozenset[str] = frozenset()) -> str:
    """The combo's pick for `port` as section `spec` wires it: the source's
    name, read behind the hands overlay groups laid over it (`groups`:
    `picture_port`); `ground`, or
    no wire (All outputs', the capture), "nothing"; a window with no wire of
    its own, "as All outputs" while the meta controller's bus cable into its
    picture stands (`bus_cuts`; None: every one), else "nothing"."""
    n = _window(port)
    if _into(spec, port) is None:
        standing = n is not None and (bus_cuts is None or bus_cuts.has(rgraph.bus_wire(n, "image")))
        return AS_ALL if standing else NOTHING
    src = _into(spec, picture_port(spec, port, groups))
    return NOTHING if src in (None, rgraph.GROUND) else src


def picture_label(spec, name: str, slots=()) -> str:
    """A combo item's words: "as All outputs" and "nothing" as they are,
    a node by its title (`label_of`; an effect's slot "acid 1 slot 2")."""
    if name in (AS_ALL, NOTHING):
        return name
    return label_of(name, slots)


def set_picture(edit: Edit, port: str, choice: str) -> str | None:
    """A page's picture combo: `choice` into `port` — a
    window's (`output.N.image`), All outputs' or the look-back's capture —
    the one wire into that port and nothing else; where hands are laid over
    the port's picture the pick lands under them (`picture_port`). A source
    is `render_wire(…, port)`; "nothing" is `ground` into a window's port,
    no wire into the others'; "as All outputs" is the meta controller's bus
    cable into the window's picture: its own wire goes and the cable is
    joined if the loadable patch had cut it. One undo step; a pick that is so already
    lands nothing ("already so")."""
    spec = _spec(edit)
    bus_cuts = _bus_cuts(edit)
    groups = overlay_groups(edit)
    if picture_now(spec, port, bus_cuts, groups) == choice:
        edit.said = "already so"
        return None
    n = _window(port)
    doc = _doc(edit)
    at = port if choice == AS_ALL else picture_port(spec, port, groups)
    if choice == NOTHING and n is not None and at == port:
        choice = rgraph.GROUND
    if choice not in (AS_ALL, NOTHING):
        return render_wire(edit, choice, at, doc=doc)
    wires = doc.get("wires", [])
    left = [x for x in wires if x["to"] != at]
    gone = [x for x in wires if x not in left]
    doc["wires"] = left
    _keep_declared(doc, [x["from"] for x in gone])
    if choice == AS_ALL and n is not None:
        return _land(edit, doc, f"unwire {port}", f"{port}: {AS_ALL}",
                     bus_cuts=bus_cuts.joining(rgraph.bus_wire(n, "image")))
    return _land(edit, doc, f"unwire {at}", f"unwired {at}")


# ---------------------------------------------------------------- a node the picker adds

# the picker's kinds that make no render node: a modifier (`of`: its kind),
# a bank's voice, a macro brought on (`of`: its id)
VALUE_ADDS = ("modifier", *BANK_SCHEMES, "macro")
NO_SUCH_MACRO = "no macro {mid}"
NO_TABLE = "no binding table to hold {what}"
VALUE_NOT_SPLICED = "a {kind} goes onto no picture cable"
# a render node's setting → the kinds that have it (`set_node_setting`)
SETTING_KINDS = {"draw": ("hands", "guide"), "blend": ("composite",), "device": ("cloud",)}
NO_SUCH_SETTING = "{name} has no {what}"


def add_picked(edit: Edit, kind: str, of: str | None = None, into=None,
               inlet: str | None = None) -> str | None:
    """What the picker or a cable's insert ▸ adds, one landing: a render node
    of `kind` (`render_add`: an effect `of` its file, a slot `of` its
    effect, a starter `of` its key, ``channels`` a switch over the channels
    into port `of`), spliced into picture cable `into` (its two ends) when
    given (`render_insert`, `inlet` the one of several; a starter laid on
    it, `render_starter`); a modifier of kind `of`; an LFO or an envelope;
    or macro `of` brought on (`Edit.show_macro`). The canvas ids it made are
    `edit.made`, a starter's left to right. Under `edit.dry` nothing is
    written. Returns the refusal in words, or None."""
    edit.made, edit.placed, edit.added = (), (), ""
    if kind in VALUE_ADDS:
        if into is not None or inlet is not None:
            return VALUE_NOT_SPLICED.format(kind=kind)
        return _add_value(edit, kind, of)
    if kind == "starter":
        why = render_starter(edit, of or "scene", into)
    elif into is not None:
        why = render_insert(edit, into, kind, of, inlet)
    elif kind == "channels":
        why = render_channel_switch(edit, of or "")
    else:
        why = render_add(edit, kind, of)
    if why is None:
        made = edit.placed or ((edit.added,) if edit.added else ())
        edit.made = tuple(f"render:{n}" for n in made)
    return why


def _add_value(edit: Edit, kind: str, of: str | None) -> str | None:
    """A modifier, a voice or a macro (`add_picked`)."""
    if kind in ("modifier", "macro") and edit.table is None:
        return NO_TABLE.format(what=f"a {kind}")
    if kind == "modifier":
        if of not in modmod.KINDS:
            return NO_SUCH_MOD.format(kind=of)
        if edit.dry:
            return None
        m = edit.add_modifier(of)
        if isinstance(m, Refusal):
            return str(m)
        edit.made, edit.said = (m.id,), f"{m.id} added"
        return None
    if kind == "macro":
        mid = of or ""
        if not is_macro(mid) or edit.reg is None or mid not in edit.reg:
            return NO_SUCH_MACRO.format(mid=mid)
        if not edit.dry:
            edit.show_macro(mid)
        edit.made, edit.said = (mid,), f"{mid} on the canvas"
        return None
    bank = bank_of(edit.router, kind)
    if bank is None:
        return NO_BANK.format(what=BANK_WORDS[kind][0])
    why = bank_refusal(bank, kind)
    if why is not None:
        return why
    if edit.dry:
        return None
    nid = edit.add_voice(kind)
    if isinstance(nid, Refusal):
        return str(nid)
    edit.made, edit.said = (nid,), f"{BANK_WORDS[kind][0]} {nid} added"
    return None


def laid_out(made: tuple[str, ...], starter: bool, at: tuple[float, float]) -> dict[str, list[int]]:
    """Where the nodes `add_picked` made start (layout units): a starter's
    run left to right from `at` (`chain_layout`), any other node at `at`."""
    if starter:
        return chain_layout([m.partition(":")[2] for m in made], at)
    return {nid: [round(at[0]), round(at[1])] for nid in made}


def value_node(nid: str) -> bool:
    """Is `nid` a node of the binding table or a bank (a modifier, a macro,
    an LFO, an envelope), which `remove_node` deletes, not the render graph?"""
    return bool(modmod.number(nid)) or is_macro(nid) or voice_of(nid) is not None


def removal_refusal(edit: Edit, nid: str, label: str = "") -> str | None:
    """Why value node `nid` may not be deleted (`Edit.remove_node`), changing
    nothing: no such modifier or macro, a lane envelope, no bank, no such
    voice. `label` names it in the words (its id when empty)."""
    label = label or nid
    if modmod.number(nid):
        return None if edit.table.modifier(nid) is not None else NOT_REMOVABLE.format(label=label)
    if is_macro(nid):
        return None if nid in edit.table.macros else NOT_REMOVABLE.format(label=label)
    hit = voice_of(nid)
    if hit is None:
        return NOT_REMOVABLE.format(label=label)
    scheme, n = hit
    if scheme == envmod.GROUP and n in LANE_ENVS:
        return LANE_ENV_KEPT.format(label=label)
    bank = bank_of(edit.router, scheme)
    if bank is None:
        return NO_BANK.format(what=BANK_WORDS[scheme][0])
    return None if n in bank.ids() else NOT_REMOVABLE.format(label=label)


def node_settings(edit: Edit, nid: str) -> dict[str, Any] | None:
    """What a render node's menu offers, as values: its section `name` and
    `kind`; the ways a composite is laid (`blends`); a point cloud's `devices` and the `device` it names; an
    effect's `slots` past the first (``[slot, k]``); whether black may be
    `keyable` and is `keyed`; the picture cables out of it (`feeds`,
    `picture_feeds`; None for a node that makes no picture) and the picture
    it leaves by (`picture`). None for no render node."""
    name, _ = spec_name(nid, edit.render)
    kind = kind_of(name) if name else None
    if kind is None:
        return None
    feeds = picture_feeds(edit, name)
    return {
        "name": name, "kind": kind,
        "blends": list(rgraph.BLENDS) if kind == "composite" else [],
        "devices": [*cloud_devices(edit), ""] if kind == "cloud" else [],
        "device": cloud_device(edit, name) if kind == "cloud" else "",
        "slots": ([[s, rgraph.slot_parts(s)[1]] for s in edit.slots_on(name)]
                  if kind == "effect" else []),
        "keyable": keyable(name), "keyed": keyed(edit, name) if keyable(name) else False,
        "feeds": None if feeds is None else [list(f) for f in feeds],
        "picture": rgraph.picture_of(name),
    }


def set_node_setting(edit: Edit, nid: str, what: str, value: Any) -> str | None:
    """A render node's setting from its menu: a composite's ``blend``
    (`render_set`; a hands node's ``draw`` is its param, and is said so), a
    point cloud's ``device`` (`set_cloud_device`), black is clear ``key``
    (`render_key`). One landing; the refusal in words, or None."""
    name, why = spec_name(nid, edit.render)
    if name is None:
        return why
    if what in SETTING_KINDS and kind_of(name) not in SETTING_KINDS[what]:
        return NO_SUCH_SETTING.format(name=name, what=what)
    if what == "device":
        return set_cloud_device(edit, name, str(value or ""))
    if what == "key":
        return render_key(edit, name, bool(value))
    return render_set(edit, name, **{what: value})


def bank_reading(router: Router | None, reg: Registry, scheme: str,
                 pid: str | None = None) -> dict[str, Any]:
    """Bank `scheme`'s voices as a picker lists them: each its node ``id``,
    its ``label`` as its node is titled (the router's published label, else
    "LFO 3" / "env 3"), the ``pin`` it leaves from (`Router.address`) and
    whether a route from it lands on param `pid` (``on``); and ``refusal``,
    why a voice may not be added (no bank, the bank full), else None."""
    bank = bank_of(router, scheme)
    names = list((getattr(router, "labels", {}) or {}).get(scheme) or [])
    on: set = set()
    lane, address = getattr(router, "lane", None), getattr(router, "address", None)
    if lane is not None and pid is not None:
        on = {lane(b.source) for b in router.table.routes_to(pid)}
    voices = []
    for k in bank_ids(router, reg, scheme):
        label = names[k - 1] if k - 1 < len(names) and names[k - 1] else (
            f"{'LFO' if scheme == 'lfo' else scheme} {k}")
        addr = address(scheme, k - 1) if address is not None else f"{scheme}:{k - 1}"
        voices.append({"id": f"{scheme}.{k}", "label": label, "pin": f"out:{addr}",
                       "on": (scheme, k - 1) in on})
    why = (NO_BANK.format(what=BANK_WORDS[scheme][0]) if bank is None
           else bank_refusal(bank, scheme))
    return {"voices": voices, "refusal": why}


def macro_reading(table: Bindings | None, reg: Registry, pid: str | None = None) -> list[dict[str, Any]]:
    """The meta controller's macros: each its ``id``, its ``label`` (ROUTING's
    and the canvas's: its own, else "macro 3"), whether it does nothing yet
    (``empty``: no label, no subscriber) and whether it base-subscribes
    param `pid` (``on``)."""
    macros = getattr(table, "macros", None) or {}
    out = []
    for p in reg.group("macro"):
        m = macros.get(p.id)
        out.append({"id": p.id,
                    "label": m.label if m is not None and m.label else f"macro {p.id.rpartition('.')[2]}",
                    "empty": m is None or m.empty,
                    "on": m is not None and pid is not None and any(s.base == pid for s in m.subs)})
    return out
