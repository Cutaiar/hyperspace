"""The loadable patch: one file that holds everything a performance moment is.
A save writes `SAVE_SCHEMA`, and a load reads that schema only.

  {"schema": SAVE_SCHEMA, "name": "TRIP", "note": "…",
   "values": {id: base, …},            the patch part (params.PARTS)
   "routes": [row, …],                 the performer rows (routing.Binding)
   "listens": [tag, …],                the listening tags (listening.Tag); none, no key
   "desk":   [row, …],                 the APC40's patch layer (routing.Binding)
   "macros": {"macro.1": {…}, …}}     the macros' labels and subscribers

``"bus": {"cut": [{"from", "to"}, …]}`` is the loadable patch's bus cuts,
`BUS_KEY`, below.

``"node_mode": [{"player", "controller", "node"}, …]`` is what each player's
controller points at: `nodemode`. It is optional, so a loadable patch with
none saves byte for byte as it would without the key; it has no schema of its
own. The rows are derived, never saved: `nodemode.fill`.

A ``media`` section holds the channels' bins:
``{"channels": {"a": ["shared:loops/tunnel.mp4", null, …], …}}``.

**The schema a save writes** is always the newest, in today's words: the
wired frame that says everything (every edge a wire, the hands entries and
`laid` written, effects only where the section names them), today's node ids
and canvas ids, every value the registry holds (the media family, the
envelopes and the sequencer, the cameras), the groups where there are any, the
spin, no retired id written back. Both Macs run the same build, so
nothing is written for an older one. **A file of any other schema is refused
whole**, in words that name the tool (`schema.old_words`): nothing lands and
the file is untouched. tools/migrate_library.py lifts an old library's files
to this schema, once (`tools/migration/`).

**The look made whole**: each hands node's look (``hands.<n>.*``; the
mirror, ``hands.mirror``, is the tracker's room setting) and the clouds'
(``cloud.<n>.*``) are patch params, saved and landed
like any value; and the **bus cuts** (which of the meta controller's cables
from All outputs into a window this loadable patch cuts: `graph.BusCuts`) are
`LoadedPatch.bus`: read from ``bus`` by a load (none: every cable stands),
written by a save when any is cut, in the dirty dot and in a load's undo step,
and what the renderer reads (`bus_source` is the loadable patches,
`graph.bus_cuts_of` reads `bus_cuts`).

**The shapes' state**: a loadable patch is a complete look, so each shape's
scale, place and turn (`shape.<n>.scale`, `shape.<n>.position.*`,
`shape.<n>.orientation.*`) and the camera's it is seen through (`camera.<n>.*`)
land like any value; what of a shape is no base is under ``"state"`` → its
node id (`STATE_KEY`, ``"shape.2"``): the **spin's orientation**, every
save's pair of quaternions (`SPIN_KEY`: a phase is no base, so ``values``
stays the bases; `ShapeState.saved_spin`), which a load **sets**
(`set_spin`), so the same loadable patch opens on the same turn; and, for
each shape that is a fractal, the fractal's settings (`FRACTAL_KEY`) and
where the view is inside it (`DIVE_KEY`). A file with no spin (one the
migration rewrote: `headless.resave`) leaves the turn spinning.

One file per loadable patch, ``<library>/loadable/<slug>.json``: one tier,
every loadable patch the user's (nothing ships, nothing is "factory", nothing
is hidden). `LoadedPatch` registers the folder with the library as a
**document kind** (`Library.kind`), so listing, load / save as / delete /
rename, the dirty dot and the file watch are the library's, and the PRESETS
page (ui_loadable.py: the strip over ``presets`` and the list) drives it. The
bank (the desk's pads, F1–F8) names these files; the meta controller holds the
bank (`library.MetaState`). It is the only kind.

A load is a scene-setter (docs/ARCHITECTURE.md §3): it writes bases and
replaces rows, never an offset. In order:

1. note what the file names that a loadable patch may not: a shared meta param
   ("`tempo.bpm` is the meta controller's, ignored"), an id nobody has, a
   ``routes`` row that is not a performer row or that aims at a param
   that is not modulatable (dropped), a row on a meta param (dropped: the
   hard rule; the file is not rewritten, and the next save leaves it out), a
   second performer on one target (the referee's, below);
2. land the values: **every** persisted param of every patch group
   gets the file's value or the value its object was built with
   (`Library._fresh_of`, never a group's ``default.json``), in registry order,
   in one go. A shared meta param is never touched. The spin (not
   persisted) is set to the file's when it has one, else left spinning;
3. replace every performer row with ``routes`` (`Bindings.set_routes`;
   the referee is first-wins, the rest in ``table.dropped`` for the
   panel);
4. replace the desk's patch layer with ``desk`` (`Bindings.set_desk`: a
   row on an invariant control or a meta param is dropped and its note joins step 1's;
   the desk drops to the patch layer, and the MIDI adapter redraws
   every ring and LED with the faders' catch cleared). A file with **no**
   ``desk`` key gets the default patch layer (`routing.factory_desk`'s
   patch rows, as a fresh loadable patch has); ``"desk": []`` is an
   empty patch layer, every loadable patch control dark;
5. replace the macros' labels and subscribers with ``macros``
   (`Bindings.set_macros`: a base subscriber on anything but a
   patch param (a meta controller one) is dropped and its note joins
   step 1's, as is a depth subscriber on a meta param's route) and land the
   base subscribers at once from the macros' bases
   just landed (`Router.follow_macros(force=True)`). The macro is the
   scene-setter of record: a param a base subscriber names ends at the
   subscriber's value even when ``values`` names it too;
6. each patch group's strip is clean against the values just
   landed, naming no module preset (a loadable patch names none);
7. the notes from step 1 are kept in ``notes`` and summed up in
   ``Library.warning`` for the panel.

A save (`document`) writes the performance snapshot, every performer row
(disabled ones too), the table's patch-layer rows (`Bindings.desk`, a
row's ``layer`` left out: every desk row is the loadable patch's), the table's
macros (`Bindings.macros_doc`), the bus cuts and the node mode. The dirty dot (`signature`) covers all of it, so a Learn,
an Unbind or an edit on the panel, which change the table and write no
file, shows as the loaded patch edited; only a save (⇧F, a pad, the
strip's save / as) writes it.

The golden frames' fixtures are tests/fixtures/presets/ (drawn by
tools/golden_frames.py).
"""

from __future__ import annotations

import copy
import json
import math
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import numpy as np

from . import (
    apc40,
    fractal,
    graphview,
    listening,
    modifiers,
    nodemode,
    patches,
    routing,
    schema,
    undo,
    writes,
)
from .fx import declare as declare_fx
from .fx import unsaid
from .geometry import SHAPES
from .graph import (
    EMPTY,
    FRAME_KEY,
    PATTERN_KIND,
    SHAPE_KIND,
    WIRED_FRAME,
    BusCuts,
    GraphError,
    GraphSpec,
    GuideAt,
    PatternAt,
    ShapeAt,
    Wiring,
    channel_name,
    overlay_composites,
    read_graph,
    split_instance,
    wired_hands_name,
    with_channels,
)
from .library import (
    LOADABLE,
    UNTITLED_PATCH,
    DocKind,
    LibraryError,
    gave_layout,
    read_positions,
    written_layout,
)
from .media import channels as media_channels
from .modifiers import Modifier
from .params import (  # noqa: F401 — UNITS, POSE_IDS…: re-exported, loadable.* names
    BODYMASK_GROUP,
    CUT_GROUP,
    DELAY_GROUP,
    DEPTH_TAPER,
    DEPTH_UNIT,
    GUIDE_KIND,
    HANDMASK_GROUP,
    HANDS_KIND,
    MATTE_GROUP,
    NODE_PARAMS,
    PAN_IDS,
    PATCH_GROUPS,
    PLANES,
    POSE_IDS,
    RESIZE_GROUP,
    SEGMENT_GROUP,
    SHAPE,
    SHARED_META_GROUPS,
    SWITCH_GROUP,
    UNITS,
    UNITS_KEY,
    declare_channels,
    declare_nodes,
    is_channel_id,
    is_meta_id,
    is_node_param,
    node_store,
    part_of,
    part_of_id,
    store_kind,
)
from .routing import MOD_OPS, Binding, is_continuous, meta_row_refusal, range_macro

# what every save writes and the one schema a load reads
SAVE_SCHEMA = schema.SAVE_SCHEMA
KIND = schema.LOADABLE_KIND
VERSIONS = (schema.SAVE_VERSION,)
# the loadable patch's bus cuts, `{"cut": [{"from", "to"}, …]}` — the
# meta controller's cables from All outputs into a window that this loadable patch cuts
# (`graph.BusCuts`); no key: every cable stands
BUS_KEY = schema.BUS_KEY
# what the controllers point at, `nodemode.NodeMode`'s JSON; no
# key: nothing does
NODE_MODE_KEY = nodemode.KEY
# each shape's state beyond its bases, by its node id, `{"shape.1": {"spin": …,
# "fractal": …, "dive": …}, "shape.2": {"spin": …}}`, each key optional
STATE_KEY = "state"
# the spin's orientation, `{"ql": [x, y, z, w], "qr": [x, y, z, w]}` — its
# pair of unit quaternions (`ShapeState.saved_spin`) — and, a compound
# shape's, each layer's own pair, `"layers": [{"spin": f, "flat": bool, "ql":
# …, "qr": …}, …]` (`ShapeState.saved_layers`), in the shape's state (it moves
# every frame: it is no base, so `values` stays the bases' snapshot)
SPIN_KEY = "spin"
SPIN_HALVES = ("ql", "qr")
SPIN_LAYERS = "layers"
# where a view is inside its fractal — the cells it has gone
# into, its depth, and inside its own turn and room placement
# (`fractal.Dive.to_json`), in the shape's state. Optional: written only
# while the view is inside a fractal
DIVE_KEY = "dive"
# inside a fractal, the space's own turn (`ShapeState.dive_turn`), a 3×3 row by
# row, in each shape's state while it is not the identity
DIVE_TURN_KEY = "dive_turn"
# a fractal's own settings — the shape panel's fractal rows, Detail,
# Reach and Near (`<shape>.frac_detail`, `.frac_far`, `.frac_near`), and
# Dive (`<shape>.frac_dive`), `{"detail", "far", "near", "dive"}`, in each
# shape's state. Optional: written while that shape is a fractal or any is
# not the fractal's own; a load with none — or a key with no "dive" — sets
# the fractal's own (1, 0, 0, 0)
FRACTAL_KEY = "fractal"
FRACTAL_KEYS = ("detail", "far", "near", "dive")
FRACTAL_OWN = {"detail": 1.0, "far": 0.0, "near": 0.0, "dive": 0.0}


def fractal_ids(sid: str) -> dict[str, str]:
    """Shape node `sid`'s fractal settings by their keys in `FRACTAL_KEY`."""
    return {k: f"{sid}.frac_{k}" for k in FRACTAL_KEYS}


def is_fractal_id(pid: str) -> bool:
    """Whether `pid` is a shape node's fractal setting, saved in its state
    and not among the values."""
    head, _, key = pid.rpartition(".")
    return store_kind(head) == SHAPE_KIND and key in {f"frac_{k}" for k in FRACTAL_KEYS}
# what a load says of a spin it could not read (two quaternions)
SPIN_UNREAD = "spin: not two quaternions of four numbers, ignored — the turn is left spinning"
# the registry groups (and lane schemes) a /2 file never names
V3_GROUPS = ("env", "seq")
# the loadable patch keys a bank writes only off its default (modbank)
V3_KEYS = ("lfos", "envs")
GROUP = LOADABLE                   # the library folder, and the strip's group
# what the new loadable patch (`UNTITLED_PATCH`, the strip's `new`) says
NEW_SAID = "new patch: default values, shape → scene → All outputs — a shape on every window"
# the default patch (`LoadedPatch.default`): the same fresh look under a
# name of its own, landed at a launch that opens no startup patch, so the
# app always comes up drawing — a tesseract turning in the scene, the
# shape `ViewState` is built with. Unsaved like a new patch: a save writes
# it into the library under this name
DEFAULT_PATCH = "hypercube"
DEFAULT_SAID = ("hypercube: the default patch — a tesseract turning in the scene, "
                "shape → scene → All outputs")
# what `Library.report` says of ids nothing has (`default` takes that line
# back)
UNKNOWN_IDS = "unknown id(s)"
# a `/7` with no graph section, or an empty one — the strip says so
NO_GRAPH_SAID = "no graph: nothing is wired — black until something is wired to an output"

# the media section
MEDIA_KEY = "media"


def spin_number(x: float) -> float:
    """One number of a saved spin: rounded to nine places (no −0.0 in a file)."""
    return round(float(x), 9) + 0.0


def shape_state(doc: Any, sid: str = SHAPE) -> dict:
    """A file's state of shape node `sid` (`STATE_KEY` → `shape.2`): {} for none."""
    state = doc.get(STATE_KEY) if isinstance(doc, dict) else None
    got = state.get(sid) if isinstance(state, dict) else None
    return got if isinstance(got, dict) else {}


def _numbered(spec: GraphSpec, cls, kind: str) -> list[str]:
    """The nodes of frame kind `kind` section `spec` holds, by their entries
    (`cls`) or a wire naming one, in number order."""
    names = {x.name for x in spec.frame_nodes if isinstance(x, cls)}
    names |= {n for w in spec.all_wires() for n in (w.src, w.node)
              if store_kind(n) == kind}
    return sorted(names, key=lambda n: split_instance(n)[1])


def _guides(spec: GraphSpec) -> list[str]:
    """The hands guides section `spec` holds, by their entries or a wire
    naming one (`hands.1.guide` …), in number order."""
    names = {x.name for x in spec.frame_nodes if isinstance(x, GuideAt)}
    names |= {n for w in spec.all_wires() for n in (w.src, w.node)
              if store_kind(n) == GUIDE_KIND}
    return sorted(names, key=lambda n: int(n.split(".")[1]))


def shape_states(doc: Any) -> dict[str, dict]:
    """A file's state of every shape node it names, by node id."""
    state = doc.get(STATE_KEY) if isinstance(doc, dict) else None
    if not isinstance(state, dict):
        return {}
    return {sid: got for sid, got in state.items()
            if store_kind(sid) == SHAPE_KIND and isinstance(got, dict)}


def _pair(doc: Any) -> tuple[list[float], list[float]] | None:
    if not isinstance(doc, dict):
        return None
    out = []
    for half in SPIN_HALVES:
        q = doc.get(half)
        if not isinstance(q, list) or len(q) != 4 or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                for v in q) or not any(q):
            return None
        out.append([float(v) for v in q])
    return out[0], out[1]


def read_spin(spin: Any) -> tuple[list[float], list[float], list] | None:
    """A file's spin: its two quaternions (`SPIN_HALVES`), each four finite
    numbers not all 0, and its layers' (`SPIN_LAYERS`: (fraction, 3D, qL,
    qR) each) — else None (no spin, or not all of one: the load says so and
    leaves the turn spinning)."""
    pair = _pair(spin)
    if pair is None:
        return None
    layers = []
    for one in spin.get(SPIN_LAYERS) or []:
        got = _pair(one)
        f = one.get("spin") if isinstance(one, dict) else None
        if (got is None or isinstance(f, bool) or not isinstance(f, (int, float))
                or not isinstance(one.get("flat"), bool)):
            return None
        layers.append((float(f), one["flat"], *got))
    return pair[0], pair[1], layers


def desk_json(rows) -> list[dict]:
    """Patch-layer rows as a loadable patch's ``desk``: each row's JSON without
    its ``layer`` — in a loadable patch every desk row is the patch layer's
    (`Bindings.set_desk` forces it on the way back in)."""
    out = []
    for b in rows:
        d = b.to_json()
        d.pop("layer", None)
        out.append(d)
    return out


def fresh_desk(profile: str = "apc40") -> list[Binding]:
    """A fresh loadable patch's desk: the default map's patch layer
    — what a file with no ``desk`` key gets. It holds
    no track fader (the faders are a loadable patch's own targets, with
    no inherited default), so a fresh loadable patch leaves S1–S8 dark; a fader row
    a loadable patch's desk holds (`track_fader`) loads, saves and lights like a
    knob's."""
    return [b for b in routing.factory_desk(profile) if b.layer == "preset"]


# ---- the render graph ----

GRAPH_KEY = "graph"
FX_GROUP = "fx"          # the effects' param group (no module presets)


class _Held:
    """The state of a graph's shape and pattern nodes that no param holds —
    a shape's spin (`phases`, `offsets`, `spins`), a pattern's media path's phase —
    by node id, as a mark took it (`GraphSection.mark`). It moves every
    frame, so it is no part of what a mark is: any two are equal, and a mark
    with nothing else changed is no undo step. A restore gives it back only
    to a node the restore made again (`GraphSection.put`)."""

    def __init__(self, states: dict[str, dict]):
        self.states = states

    def __eq__(self, other: object) -> bool:
        # (by name, not class: one from before a hot reload of this module
        # is the same kind of thing)
        return type(other).__name__ == "_Held"

    __hash__ = None  # type: ignore[assignment]

    @staticmethod
    def take(store: dict) -> _Held:
        out: dict[str, dict] = {}
        for sid, st in store.items():
            kind = store_kind(sid)
            if kind == SHAPE_KIND and hasattr(st, "spins"):
                out[sid] = {"phases": list(st.phases), "offsets": list(st.offsets),
                            "spins": copy.deepcopy(st.spins)}
            elif kind == PATTERN_KIND and hasattr(st, "media_phase"):
                out[sid] = {"media_phase": st.media_phase}
        return _Held(out)

    @staticmethod
    def give(held: object, store: dict, made: Iterable[str]) -> None:
        """Each of `made` (nodes a restore declared afresh) its state again
        from `held` — read by its `states`, so one taken before a hot reload
        of this module gives as well."""
        states = getattr(held, "states", None)
        if not isinstance(states, dict):
            return
        for sid in made:
            st, got = store.get(sid), states.get(sid)
            if st is not None and isinstance(got, dict):
                for k, v in got.items():
                    setattr(st, k, copy.deepcopy(v))


class GraphSection:
    """The loaded patch's ``graph`` section, landed.

    A loadable patch may carry the render graph it wants as plain JSON
    (`graph.GraphSpec`: node instances and their wiring — never a param).
    The section is all there is. A file with none (or an
    empty one) is the empty frame — black, said (`NO_GRAPH_SAID`); a
    refused wire is dropped, said, never replaced by a default; a section
    this build cannot read at all (an unknown node kind, a bad value) is a
    note and black, never a crash — and that section is kept as the file
    had it, so a save does not throw away what a newer build wrote. (An
    old file never reaches here: the tool lifts it first.)

    Landing a graph (`land`) is a scene-setter over three objects:

    - **the registry**: each effect node's params, `acid.1.*`, `acid.2.*`
      (`FxState.hold` + `fx.declare`: its own on, mix, speed, blend and
      knobs — patch params, so the loadable patch's `values` carry them),
      and each node of an id-rule kind's `<node id>.<key>` (a switch's
      `switch.1.select`, a resize's `resize.1.*` …: `params.declare_nodes`,
      by its entry, reached or not; patch params, their values in the
      loadable patch's `values`), a hands node's `hands.<n>.*` among them
      (its `GhostState` in the node store, following the room's mirror,
      `hands.mirror`), and each keyed node's black is clear,
      `<node id>.key.*`;
    - **the renderer** (when attached, `attach`): `Renderer.wiring` (what
      the frame is built from: `graph.EMPTY` with nothing landed) and
      `Renderer.ghost_states` (every hands node's state, from the node
      store, each drawn by its own `Ghost`);
    - **the effects**: exactly the nodes the section names exist
      (`FxState.hold`).

    Owned by `LoadedPatch` (`LoadedPatch.graph`); the app and the tools attach the
    renderer."""

    # the graph epoch this section last landed under (`writes.landed`); class-level
    # so a section from before a hot reload has one
    epoch: int = 0

    def __init__(self, reg, fx=None, renderer=None):
        self.reg = reg
        self.fx = fx if fx is not None else getattr(reg, "fx_state", None)
        self.renderer = None
        self.spec: GraphSpec | None = None      # None: nothing landed (black)
        self.doc: dict | None = None            # the section a save writes (None: none)
        # the section as the load wired it, when it is not `doc`
        # — a load's: `doc` is then the file's own section, as read, and
        # this the wired frame the load made of it, which a save writes.
        # None: `doc` is the section (a GRAPH edit's)
        self.free: dict | None = None

        # told after every landing — `LoadedPatch`
        # points it at `settle_groups`, so a group's member list loses a
        # deleted node in the same operation, never on the next draw or save
        self.on_land: Callable[[], None] | None = None
        # the loaded patch whose groups say which composites lay the hands
        # over a picture (`graph.overlay_composites`); `LoadedPatch` sets it
        self.groups_of: Any = None
        if renderer is not None:
            self.attach(renderer)

    def attach(self, renderer) -> None:
        """Hand the renderer the wiring and the hands states landed."""
        self.renderer = renderer
        self._push()

    @property
    def wiring(self) -> Wiring:
        return self.spec.wiring() if self.spec is not None else EMPTY

    def read(self, section) -> tuple[GraphSpec | None, dict | None, list[str]]:
        """(spec, the section to keep, notes) for a `/7` file's ``graph``
        value (None: the file has none). Reads, lands nothing.

        Nothing is filled in. No section, or an empty
        one, is the empty frame, said (`NO_GRAPH_SAID`); a wire or an entry
        this build refuses is dropped, said, and the section kept is the
        one that landed (`to_json`: a save writes what runs); a section it
        cannot read at all is black — (None, the file's section kept as it
        was, so a newer build's words survive a save, the note)."""
        # (empty `nodes` and `wires` lists are the empty frame too: the
        # migration ladder writes them out for a file that had none)
        bare = ({k: v for k, v in section.items() if not (k in ("nodes", "wires") and v == [])}
                if isinstance(section, dict) else section)
        if section is None or bare == {} or bare == {FRAME_KEY: WIRED_FRAME}:
            spec = read_graph({FRAME_KEY: WIRED_FRAME})
            return spec, spec.to_json(), [NO_GRAPH_SAID]
        files = self.files()
        try:
            spec = read_graph(section, effects=files)
        except GraphError as e:
            return None, copy.deepcopy(section), [f"graph: {e}; not read — black"]
        return spec, spec.to_json(), [f"graph: {n}; dropped" for n in spec.notes]

    def files(self) -> set[str] | None:
        """The effect files on disk (None: no FxState to ask) — what a
        wire may name: held or not."""
        fx = getattr(self, "fx", None)
        if getattr(fx, "files", None):
            return set(fx.files)
        return ({fx.file_of(n) for n in fx.specs}       # (a stand-in FxState: its specs)
                if fx is not None and getattr(fx, "specs", None) else None)

    def land(self, spec: GraphSpec | None, doc: dict | None = None,
             free: dict | None = None) -> None:
        """Make `spec` the graph (None: the default): declare and drop the
        instances' params, and hand the renderer its wiring. `doc` is the
        section a save writes back; `free` the same graph in the
        free graph's words when `doc` is the file's from before them (a
        load: `free_doc`). With no `free` (an edit on the GRAPH page) `doc`
        is both. Every load's and every GRAPH edit's graph is a
        wired frame, and that is what a save writes.

        A hands node's look is the loadable patch's values; its mirror
        is the room's one, `hands.mirror`. Dropping a node takes only this
        deck's params.

        Every media channel the graph has gets an entry of its own
        (`graph.with_channels`): one a wire or a key alone declared stays
        when a later edit takes that wire or key away, so only a Delete
        removes a channel and its bin. Every landing moves the graph epoch
        and keeps it as the section's (`epoch`, `writes.landed`)."""
        if spec is not None:
            entered = with_channels(spec, spec.channel_letters())
            if entered is not spec:
                spec, doc, free = entered, entered.to_json(), None
        self._settle(spec)
        self.spec, self.doc = spec, copy.deepcopy(doc)
        self.free = copy.deepcopy(free)
        self.epoch = writes.landed()
        self._push()
        if self.on_land is not None:
            self.on_land()

    def names(self, spec: GraphSpec | None) -> dict[str, Any]:
        """The node instances `spec` declares (None: none), by kind — what a landing
        settles: ``fx`` (the effect instances that exist, `FxState.held`'s word),
        ``hands``, ``switch``, ``resize``, ``delay``, ``matte``, ``cut``,
        ``segment``, ``key`` (the nodes keyed), ``handmask``, ``bodymask``,
        ``cloud``, ``composite``, ``shape`` and ``pattern`` (entered or
        wired), ``camera``, ``instances`` and ``channel`` (the media channels'
        letters)."""
        if spec is None:
            return {"fx": frozenset(), "hands": [], "switch": [], "resize": [], "delay": [],
                    "matte": [], "cut": [], "segment": [], "key": [], "cloud": [],
                    "handmask": [], "bodymask": [], "composite": [], "shape": [], "pattern": [],
                    "camera": [], "instances": [], "channel": []}
        return {"fx": frozenset(spec.effect_names()),
                # the hands nodes, by their entries
                "hands": [wired_hands_name(h.n) for h in spec.hands],
                "switch": [sw.name for sw in spec.switches],
                "resize": [z.name for z in spec.resizes],
                "delay": [d.name for d in spec.delays],
                # the mattes, cuts and segments, by their entries
                "matte": [m.name for m in spec.mattes],
                "cut": [c.name for c in spec.cuts],
                "handmask": [x.name for x in spec.handmasks],
                "bodymask": [x.name for x in spec.bodymasks],
                "segment": [x.name for x in spec.segments],
                # the point clouds, by their entries
                "cloud": [c.name for c in spec.clouds],
                # the composites, by their entries
                "composite": [c.name for c in spec.composites()],
                # the hands guides, by a wire naming one
                "guide": _guides(spec),
                # the shapes and the faces patterns, by their entries or a
                # wire naming one
                "shape": _numbered(spec, ShapeAt, SHAPE_KIND),
                "pattern": _numbered(spec, PatternAt, PATTERN_KIND),
                # the cameras, by their entries
                "camera": [x.name for x in spec.cameras],
                # the instancing nodes, by their entries
                "instances": [x.name for x in spec.instancers],
                # the nodes the graph keys (black is clear)
                "key": list(getattr(spec, "keys", ())),
                # the media channels, by letter: entered, wired or keyed
                "channel": list(spec.channel_letters())}

    def _settle(self, spec: GraphSpec | None) -> None:
        """Declare `spec`'s instances and drop the others'."""
        reg, names = self.reg, self.names(spec)
        if self.fx is not None:
            # the effects the section names, and no others
            changed = self.fx.hold(names["fx"])
            if changed:
                declare_fx(reg, self.fx, changed)
        # each node of an id-rule kind its params, by its entry — reached
        # or not, so an unwired node keeps its knobs —, each keyed node
        # its black is clear, by the section's `keys`, and the nodes every
        # deck has whatever the section names (`NodeParams.always`: the shape)
        for kind, kept in NODE_PARAMS.items():
            declare_nodes(reg, kind, [*kept.always, *names.get(kind, [])])
        # each media channel's params, and the deck's channels held
        declare_channels(reg, names.get("channel", []))

    def free_doc(self) -> dict | None:
        """The section in the free graph's words (the
        wired frame every load lands): what a save writes (always
        `/7`) — `free` when the load kept the file's section beside it,
        else `doc`."""
        free = getattr(self, "free", None)      # (a section from before a hot reload)
        return free if free is not None else self.doc

    def mark(self) -> tuple:
        """What is landed, for an undo of a load (`library.Marks`) — and
        which effect instances exist (`FxState.held`)."""
        held = getattr(self.fx, "held", None)
        return (self.spec, copy.deepcopy(self.doc), copy.deepcopy(getattr(self, "free", None)),
                held, _Held.take(node_store(self.reg)))

    def put(self, mark: tuple) -> None:
        """Land what `mark` held again (an undo of a load), first. (A mark
        may hold no free section: `free` is then None.)"""
        spec, doc, free = (*mark, None)[:3]
        if (spec, doc, free) != (self.spec, self.doc, getattr(self, "free", None)):
            had = set(node_store(self.reg))
            self.land(spec, doc, free)
            # a node this made again (an undone delete) gets back its own
            # state no param holds: a shape's spin, a pattern's media phase
            if len(mark) > 4:
                _Held.give(mark[4], node_store(self.reg), set(node_store(self.reg)) - had)
        # the instances that existed (every file, before a graph
        # had landed), as they were
        fx = self.fx
        held = mark[3] if len(mark) > 3 else None
        if len(mark) > 3 and fx is not None and getattr(fx, "held", None) != held:
            changed = fx.hold(held)
            if changed:
                declare_fx(self.reg, fx, changed)

    def _push(self) -> None:
        r = self.renderer
        if r is None:
            return
        r.wiring = self.wiring
        r.overlays_of = lambda: overlay_composites(self.groups_of)
        store = node_store(self.reg)
        r.ghost_states = {sid: st for sid, st in store.items()
                          if store_kind(sid) == HANDS_KIND}


# the loadable patch's modifier nodes (`modifiers.Modifier`), a list of
# entries after `routes` — ``{"id": "mod.1", "kind": "smooth", "in":
# ["hand:right.energy"], "attack": 0.05, "release": 0.6}``. No schema bump:
# an older build ignores the key (and a route on a ``mod:`` lane is a
# dormant row there)
MODIFIERS_KEY = "modifiers"
# where the GRAPH page's nodes the look holds sit (the
# modifiers, the macros, the render nodes and their params) —
# ``{"<node id>": [x, y]}``, written after everything else, one node a
# line; the meta controller's nodes are the meta controller's (library.LAYOUT). No key: laid out
# automatically, no note and no dirt. An older build ignores the key
LAYOUT_KEY = "layout"
# the GRAPH page's groups — a fold of the canvas
# and a list in the file, never a node of the renderer (`build_graph`, the
# signature and the goldens see the flat graph) — ``[{"id": "group.1",
# "name": "acid wash", "patch": "acid-wash", "nodes": ["render:acid.2",
# "mod.3"], "open": false}]``, written after `layout`, only when there is
# one (then the file is `/8`). `patch` is provenance (the slug it was
# spawned from), never re-read; a group's position is its members'
GROUPS_KEY = schema.GROUPS_KEY
GROUP_NAME = "group {n}"
GROUP_GONE = "group {name}: {node} is not in the patch — left out"
GROUP_REFUSED = "group {name}: {why}"
GROUP_EMPTY = "group {name}: nothing of it is in the patch — left out"
GROUP_TWICE = "group {name}: {node} is in group {other} already — left out"
GROUP_BAD = "groups: an entry that is not a group, ignored"
# the patch groups a load leaves unlabelled: a macro's meaning is its
# subscribers and a modifier's params are its entry, both the loadable patch's
# (a switch's pick means nothing without the loadable patch's graph; nor a
# resize's values, a matte's, a cut's or a segment's). The effects' group has
# no module presets either (`library.NO_PRESETS`), and is labelled clean like
# any other patch group
NO_MODULE = ("macro", modifiers.GROUP, SWITCH_GROUP, DELAY_GROUP, RESIZE_GROUP, MATTE_GROUP, CUT_GROUP,
             HANDMASK_GROUP, BODYMASK_GROUP,
             SEGMENT_GROUP)


group_number = schema.group_number    # `group.3` → 3 (the one rule, GRAPH's too)


def group_entry(g: dict) -> dict:
    """A group's entry in the file's key order: id, name, patch (when it
    has one), nodes, the roles of its device members (`devices`, when it
    has any), open — and `kept_by_host` (the rows a
    spawn's conflict sheet gave the loadable patch) when present."""
    out = {"id": g["id"], "name": g["name"]}
    if g.get("patch"):
        out["patch"] = g["patch"]
    out["nodes"] = list(g["nodes"])
    if g.get("devices"):
        out["devices"] = list(g["devices"])
    out["open"] = bool(g.get("open"))
    if g.get("kept_by_host"):
        out["kept_by_host"] = copy.deepcopy(list(g["kept_by_host"]))
    return out


def read_groups(raw, held, refusal: Callable[[list[str]], tuple[set, list[str]]] | None = None
                ) -> tuple[list[dict], list[str]]:
    """A file's `groups` → (the groups, the
    notes). A member id the loadable patch does not hold (`held`, the canvas ids
    its graph, modifiers and voices make) is left out with a note ("group
    acid wash: acid.3 is not in the preset — left out"); one a group may
    not hold (`refusal(ids)` → (the ids kept, the words for the rest):
    `patches.groupable`'s rule) is left out in its words; a node already in an
    earlier group is left out of the later; a group left with no member is
    dropped, said — but a group of devices alone (an interface's) stands; an
    entry that is not a group is ignored, said. Pure."""
    groups: list[dict] = []
    notes: list[str] = []
    seen: dict[str, str] = {}
    bad = False
    for g in raw if isinstance(raw, list) else ([] if raw is None else [raw]):
        if (not isinstance(g, dict) or not group_number(g.get("id"))
                or not isinstance(g.get("nodes"), list)):
            bad = True
            continue
        name = g.get("name") if isinstance(g.get("name"), str) and g.get("name") else (
            GROUP_NAME.format(n=group_number(g["id"])))
        if any(x["id"] == g["id"] for x in groups):
            bad = True
            continue
        ids = [x for x in dict.fromkeys(g["nodes"]) if isinstance(x, str)]
        kept = []
        for cid in ids:
            if cid not in held:
                notes.append(GROUP_GONE.format(name=name, node=cid.removeprefix("render:")))
            elif cid in seen:
                notes.append(GROUP_TWICE.format(name=name, node=cid.removeprefix("render:"),
                                                other=seen[cid]))
            else:
                kept.append(cid)
        if refusal is not None and kept:
            ok, words = refusal(kept)
            notes += [GROUP_REFUSED.format(name=name, why=w) for w in words]
            kept = [cid for cid in kept if cid in ok]
        devices = [d for d in dict.fromkeys(g.get("devices") or ())
                   if isinstance(d, str) and d] if isinstance(g.get("devices"), list) else []
        if not kept and not devices:
            notes.append(GROUP_EMPTY.format(name=name))
            continue
        for cid in kept:
            seen[cid] = name
        patch = g.get("patch") if isinstance(g.get("patch"), str) else None
        kept_by = g.get("kept_by_host") if isinstance(g.get("kept_by_host"), list) else None
        groups.append(group_entry({"id": g["id"], "name": name, "patch": patch, "nodes": kept,
                                   "devices": devices, "open": g.get("open") is True,
                                   "kept_by_host": kept_by}))
    if bad:
        notes.append(GROUP_BAD)
    return groups, notes


def _bank_prefix(pid: str) -> str:
    """A bank voice's param prefix, ``lfo.7.depth`` → ``lfo.7.``; "" for
    an id that names no voice."""
    head, _, rest = pid.partition(".")
    n, dot, _ = rest.partition(".")
    return f"{head}.{n}." if dot and n.isdigit() else ""


def dumps(doc: dict) -> str:
    """A loadable patch as file text: one route or desk row per line, so a diff
    reads as a binding; the values one per line."""
    parts = []
    for key, v in doc.items():
        if (key == GRAPH_KEY and isinstance(v, dict) and set(v) == {"nodes"}
                and isinstance(v["nodes"], list)):
            # the graph: one node per line, like a row
            rows = ",\n".join("  " + json.dumps(n) for n in v["nodes"])
            text = '{"nodes": [\n' + rows + '\n ]}' if v["nodes"] else '{"nodes": []}'
        elif (key == GRAPH_KEY and isinstance(v, dict) and set(v) == {"nodes", "wires"}
                and isinstance(v["nodes"], list) and isinstance(v["wires"], list)):
            # the nodes, then the wires, one a line
            halves = []
            for part in ("nodes", "wires"):
                rows = ",\n".join("  " + json.dumps(n) for n in v[part])
                halves.append(f'"{part}": [\n{rows}\n ]' if v[part] else f'"{part}": []')
            text = "{" + ",\n ".join(halves) + "}"
        elif (key == GRAPH_KEY and isinstance(v, dict) and v.get(FRAME_KEY) == WIRED_FRAME
                and set(v) <= {FRAME_KEY, "nodes", "wires", "keys"}
                and all(isinstance(v.get(k, []), list) for k in ("nodes", "wires", "keys"))):
            # the wired frame every save writes — the marker, then
            # the nodes and the wires, one a line; the keyed nodes on
            # one line after them (every migrated look-back has one)
            halves = [f'"{FRAME_KEY}": {json.dumps(v[FRAME_KEY])}']
            for part in ("nodes", "wires"):
                if part not in v:
                    continue
                rows = ",\n".join("  " + json.dumps(n) for n in v[part])
                halves.append(f'"{part}": [\n{rows}\n ]' if v[part] else f'"{part}": []')
            if "keys" in v:
                halves.append(f'"keys": {json.dumps(v["keys"])}')
            text = "{" + ",\n ".join(halves) + "}"
        elif key == LAYOUT_KEY and isinstance(v, dict) and v:
            # the GRAPH page's positions: one node a line
            rows = ",\n".join(f"  {json.dumps(k)}: {json.dumps(xy)}" for k, xy in v.items())
            text = "{\n" + rows + "\n }"
        elif (key == MEDIA_KEY and isinstance(v, dict) and set(v) == {"channels"}
                and isinstance(v["channels"], dict) and v["channels"]):
            # the bins, one channel a line
            rows = ",\n".join(f"  {json.dumps(c)}: {json.dumps(b)}"
                               for c, b in v["channels"].items())
            text = '{"channels": {\n' + rows + '\n }}'
        elif (key in ("routes", listening.KEY, MODIFIERS_KEY, "desk", GROUPS_KEY, NODE_MODE_KEY)
              and isinstance(v, list)):
            if v:
                rows = ",\n".join("  " + json.dumps(r) for r in v)
                text = f"[\n{rows}\n ]"
            else:
                text = "[]"
        elif isinstance(v, dict) and v:
            text = json.dumps(v, indent=1).replace("\n", "\n ")
        else:
            text = json.dumps(v)
        parts.append(f" {json.dumps(key)}: {text}")
    return "{\n" + ",\n".join(parts) + "\n}\n"


GRIP_PREFIX = "grip."


def _grip_unless_used(values: dict[str, Any], state) -> dict[str, Any]:
    """`values` less every `grip.*` while each is its default — a look
    that never used the grip says nothing of it, so every look from before
    saves byte for byte as it did, and loads with the grip off (a missing id is
    its default. A look that uses it says nothing of its target while that is
    the default (`grip.target`, `shape.1`), so a look saved before the grip had
    a target saves byte for byte as it did. The defaults are a fresh state of
    the grip's own class (`grip.GripState`), read duck-typed: this module
    imports no grip."""
    if state is None:
        return values
    fresh = type(state)()
    grip = {k: v for k, v in values.items() if k.startswith(GRIP_PREFIX)}
    if all(getattr(fresh, k[len(GRIP_PREFIX):], object()) == v for k, v in grip.items()):
        return {k: v for k, v in values.items() if not k.startswith(GRIP_PREFIX)}
    target = f"{GRIP_PREFIX}target"
    if target in values and getattr(fresh, "target", object()) == values[target]:
        return {k: v for k, v in values.items() if k != target}
    return values


class LoadedPatch:
    """The loaded patch over one library, registry and router.

    Built as ``LoadedPatch(lib, reg, router)`` once the router exists (app.main);
    it registers the ``presets`` document kind and makes itself
    ``lib.loaded_patch``, which the meta controller's bank (F-keys, the patch row)
    loads and saves through. The kind's hooks look this object's methods
    up at call time, so a hot reload that re-classes it reaches them.

    What is loaded is this object's own — `landing`, (the
    loaded patch's name, what its load or save produced — the signature
    the dirty dot compares against —, how to re-apply it), which
    `Library._landed` / `current` / `is_dirty` hand here for the loadable patches
    group (`Library._owner`) — and so are the loadable patch's bus cuts (`bus`)."""

    # on the class: a `LoadedPatch` from before a hot reload has them
    landing: tuple = (None, None, None)
    bus: BusCuts = BusCuts()
    # patches applied to this deck, counted: the one mark that moves when
    # a patch is **loaded** and not when one is saved, renamed or edited. `landing`
    # cannot stand in — Save As lands a fresh one over the same look — and nor can
    # its signature, which is the dirty dot's and so leaves out the pose a load
    # applies (`POSE_IDS`), making two patches that differ only in their turn alike.
    loads: int = 0

    def __init__(self, lib, reg, router):
        self.reg, self.router = reg, router
        # the library as this deck sees it, so nothing this object
        # does through it can reach another deck, whichever the panel is on
        on_deck = getattr(lib, "on_deck", None)
        self.lib = lib = on_deck(self) if on_deck is not None else lib
        base = getattr(lib, "base", lib)
        # the patch groups' landings (`Library._labels`) and the bank's
        # lit slot (`MetaState.active`) on this deck
        self.labels: dict[str, tuple] = {}
        first = getattr(base, "loaded_patch", None) is None
        self.active_slot = (getattr(base.meta_state, "__dict__", {}).get("active", -1)
                            if first and hasattr(base, "meta_state") else -1)
        self.note = ""
        self.notes: list[str] = []       # step 1's notes from the last load
        self.desk_notes: list[str] = []  # the desk rows the last load dropped (set_desk)
        # the GRAPH page's positions of the look's nodes
        self.layout: dict[str, list[float]] = {}
        # the highest group number this loadable patch has
        # allotted since its load — the file's highest at the load, counting
        # entries the load dropped — so a group's id is never one a group
        # of this loadable patch's life had: the one authority for the next number
        # (`graphview.Edit.land_group` takes `group_high + 1` and bumps it;
        # the `groups` setter raises it to the highest assigned; the marks
        # carry it beside the groups; not saved: a reload starts again from
        # the file's own)
        self.group_high = 0
        # the GRAPH page's groups (`GROUPS_KEY` entries; the
        # `groups` property, so an assignment seeds the floor)
        self.groups = []
        # the live loadable patch came from `new` and has never
        # been saved — save names it (whatever a file of its name holds);
        # a load or a save clears it (`_landed`)
        self.unsaved = False
        # the loaded patch's graph section (its instances'
        # params, the renderer's wiring once one is attached)
        self.graph = GraphSection(reg)
        # the bus cuts the loaded patch holds (`graph.BusCuts`)
        self.bus = BusCuts()
        self.landing = (None, None, None)
        # membership is settled where what the loadable patch holds changes
        # — a landing, the table's modifiers, a bank's voices
        self.graph.on_land = self.settle_groups
        self.graph.groups_of = self
        router.table.on_modifiers = self.settle_groups
        for bank in self.banks().values():
            bank.on_change = self.settle_groups
        # this deck's hooks for the loadable patches kind (`DeckLibrary._kinds`); the
        # one library's read through `lib.loaded_patch`, the loadable patches of the deck the
        # panel is on: the first `LoadedPatch` over a library declares
        # them and is that until a pointer takes over
        self.doc_kind = DocKind(KIND, tuple(VERSIONS),
                                lambda doc, path: self.load_doc(doc, path),
                                lambda name: self.document(name),
                                lambda: self.signature(),
                                lambda doc: dumps(doc))
        if first:
            base.kind(GROUP, KIND,
                      load=lambda doc, path: base.loaded_patch.load_doc(doc, path),
                      document=lambda name: base.loaded_patch.document(name),
                      signature=lambda: base.loaded_patch.signature(),
                      versions=VERSIONS,
                      text=lambda doc: dumps(doc))
            base.on_load(GROUP, lambda name: base.loaded_patch._landed(name))
            base.loaded_patch = self
        self.listeners: list = []        # called with the name after every load (app.py)

    # ---- the API ----

    @property
    def media(self):
        """The eight media channels the registry's ``media.*`` params write
        (`build_registry`'s `media`): their bins are this loadable patch's
        ``media`` section. None on a registry with no media."""
        return getattr(self.reg, "media", None)

    @property
    def current(self) -> str | None:
        """The loaded patch's name."""
        return self.landing[0]

    @property
    def loaded(self):
        """What the last load or save produced — the signature the dirty
        dot compares against; None: nothing to compare (nothing loaded)."""
        return self.landing[1]

    def is_dirty(self, signature: tuple | None = None) -> bool:
        """Has the live look moved off what the loaded patch produced?
        Within undo's tolerance (`undo.alike`); nothing loaded is clean, a
        new loadable patch never saved (`land_unsaved`'s ()) is dirty.
        `signature`: the live look's, when the caller has just taken it."""
        ref = self.loaded
        return ref is not None and not undo.alike(
            self.signature() if signature is None else signature, ref)

    @property
    def bus_cuts(self) -> BusCuts:
        """The bus cuts, as `graph.bus_cuts_of` reads a renderer's
        `bus_source` (the loadable patches are it)."""
        return self.bus

    def load(self, name: str) -> list[str]:
        """Load a loadable patch by name through the library (which records it as
        the strip's current and its clean reference); returns the ids the
        file names that nothing has."""
        missing = self.lib.load(GROUP, name)
        self._warn(name)
        return missing

    def save_as(self, name: str) -> Path:
        """The live state as a loadable patch (a file of that name is written over,
        its old text kept in the trash)."""
        return self.lib.save_as(GROUP, name)

    def new(self, at: tuple[float, float] = (0.0, 0.0)) -> list[str]:
        """A new loadable patch: the library's fresh values
        for every patch group (the reset `MetaState.new` uses, so
        nothing of the loadable patch loaded before survives), no routes, the desk
        written out as the default patch layer (a file with no `desk` key
        gets that layer and `"desk": []` an empty one — the blank loadable patch
        says which), and a section of the scene chain and no media channel —
        `shape → scene → output.all.image` and `camera.1 → scene.camera`, plain faces
        (`graphview.SCENE_CHAIN`) — so, with the meta controller's bus cables, a shape
        on every window. Its nodes are laid out in the
        loadable patch's layout map from `at`
        (`graphview.new_layout`; layout units: the GRAPH page's
        `ui_graph.in_view`), not left to the automatic layout. The
        meta controller's params stay. One undo step, named `untitled`, dirty and
        `unsaved` until it is saved."""
        undo.push_on(self.reg, "new patch", load=True)    # the load below joins this step
        return self._land_fresh(UNTITLED_PATCH, NEW_SAID, at)

    def default(self) -> list[str]:
        """The default patch: `new`'s look under the name `hypercube`
        (`DEFAULT_PATCH`) — fresh values, so the tesseract `ViewState` is
        built with, turning, and the scene chain wired to All outputs — and
        no undo step, since it is what a launch starts from.

        It carries **no layout**: GRAPH lays every node out in its area, so
        the page opens as a tidy leaves it (`ui_graph.tidy` forgets the
        stored positions to get the same picture). A new patch places its
        chain where the canvas is looking; a launch is looking nowhere yet.

        `Deck.build` lands it when the launch opens no patch (none named, or
        the named one gone) and nothing else has landed, so the app always comes up drawing.
        `unsaved` until it is saved, like a new patch — but clean, not dirty:
        nothing has been edited since the app came up, so the dot lights at
        the first move, not at the launch.

        The landing's unknown ids are every effect file's params, declared
        before any graph landed and dropped by a frame that holds no effect:
        no news at a launch, so that one line is taken back and whatever the
        launch itself warned of stands."""
        lib = self.lib
        before = lib.warning
        said = self._land_fresh(DEFAULT_PATCH, DEFAULT_SAID, None)
        if UNKNOWN_IDS in lib.warning:
            lib.warning = before
        # what the dirty dot compares against: the look as it was just
        # landed (`land_unsaved` leaves a new patch with nothing to be clean
        # against, which is the strip's rule for a patch someone started)
        lib._landed(GROUP, DEFAULT_PATCH, self.signature())
        return said

    def _land_fresh(self, name: str, said: str,
                    at: tuple[float, float] | None) -> list[str]:
        """Land the fresh look — the library's fresh values for every patch
        group, no routes, the default patch layer, the scene chain — as the
        unsaved loadable patch `name`, and say `said`. `at` lays the chain's
        nodes out from there; None carries no layout at all, leaving
        every node to the canvas's own."""
        lib, reg = self.lib, self.reg
        values = {k: v for k, v in lib._fresh_all().items()
                  if k in reg and reg[k].group in PATCH_GROUPS
                  and reg[k].group != modifiers.GROUP and reg[k].persist
                  and not is_node_param(k)}
        doc = {"schema": SAVE_SCHEMA, "name": name, "values": values,
               "routes": [], "macros": {},
               "desk": desk_json(fresh_desk(self.router.table.profile)),
               GRAPH_KEY: read_graph({
                   FRAME_KEY: WIRED_FRAME, "nodes": [dict(e) for e in graphview.SCENE_NODES],
                   "wires": [{"from": a, "to": b} for a, b in graphview.SCENE_CHAIN]}).to_json()}
        # each bank's voices a new patch starts with, and only their knobs
        voices = {f"{bank.SCHEME}.{n}." for bank in self.banks().values() for n in bank.fresh()}
        for bank in self.banks().values():
            if bank.fresh() != list(bank.DEFAULT):
                doc[bank.KEY] = bank.fresh()
        banked = {bank.SCHEME for bank in self.banks().values()}
        values = {k: v for k, v in values.items()
                  if k.partition(".")[0] not in banked or not _bank_prefix(k)
                  or _bank_prefix(k) in voices}
        doc["values"] = values
        if at is not None:
            doc[LAYOUT_KEY] = graphview.new_layout(at)
        lib.land_unsaved(GROUP, name, doc)
        self.unsaved = True               # (after the load hook cleared it)
        lib.say(said)
        return [said]

    def _restore(self, values: dict) -> None:
        """Values onto this deck's own registry, in its order
        (`Library.restore`'s rule, whichever registry the library attached)."""
        reg = self.reg
        reg.restore({p.id: values[p.id] for p in reg if p.id in values})

    def load_doc(self, doc: dict, path: Path | None = None) -> list[str]:
        """Apply a loadable patch document — the kind's loader.
        Returns the unknown ids; the notes land in `notes`."""
        lib, reg, table = self.lib, self.reg, self.router.table
        notes: list[str] = []
        # 0. the schema: this build reads its own and nothing else — an
        #    older file is refused whole, in words naming the tool that lifts
        #    it; nothing lands and the file is untouched
        refused = schema.refusal(doc, where=path.name if path is not None else "the patch")
        if refused:
            raise LibraryError(refused)
        gs = self._graph_section()
        spec, section, graph_notes = gs.read(doc.get(GRAPH_KEY))
        notes += graph_notes
        # 1. what the file names that a loadable patch may not carry — all parsed
        #    before anything lands, so a bad row leaves the state alone. An
        #    id of a node instance (`acid.2.mix`, `hands.2.on`) is looked
        #    at once this file's graph has landed — against the params that
        #    graph holds, never the ones the last loadable patch's graph left
        values: dict[str, Any] = {}
        unknown: list[str] = []
        later: dict[str, Any] = {}
        # each bank's membership (``"lfos": [1, 3, 7]``; none in
        # the file, the default four), declared before the values land — so
        # a knob of a voice this registry lacks yet waits in `later`
        members: dict[str, list[int]] = {}
        for scheme, bank in self.banks().items():
            members[scheme], bank_notes = bank.parse(doc.get(bank.KEY))
            notes += bank_notes
        bank_ids = {f"{s}.{n}." for s, ids in members.items() for n in ids}
        for pid, v in dict(doc.get("values") or {}).items():
            p = reg.get(pid)
            if pid in schema.RETIRED_IDS:
                continue
            if p is None and _bank_prefix(pid) in bank_ids:
                later[pid] = v
            elif pid.startswith(modifiers.PREFIX):
                # a modifier's param is set by its entry (`modifiers`), never here
                notes.append(f"{pid} is a modifier's: set in its entry, ignored")
            elif (is_node_param(pid) or is_channel_id(pid)
                  or schema.effect_of(pid) is not None):
                # (a switch's `select` too — its graph declares it;
                # and a resize's, matte's and cut's values; and every
                # effect node's — it exists only where its graph names it)
                later[pid] = v
            elif p is None:
                unknown.append(pid)
            elif part_of(p) == "shared_meta":
                notes.append(f"{pid} is the meta controller's, ignored")
            elif part_of(p) != "patch" or not p.persist:
                notes.append(f"{pid} is not part of a patch, ignored")
            else:
                values[pid] = v
        if unknown:
            shown = ", ".join(unknown[:4]) + ("…" if len(unknown) > 4 else "")
            notes.append(f"{len(unknown)} unknown id(s): {shown}")
        # each shape's spin is both quaternions or none — a part of one, or
        # a value that is no finite number, is said and the turn left
        # spinning, as a file with no spin leaves it
        turns: dict[str, tuple[list[float], list[float], list]] = {}
        for sid, own in shape_states(doc).items():
            turn = read_spin(own.get(SPIN_KEY))
            if own.get(SPIN_KEY) is not None and turn is None:
                notes.append(f"{sid}: {SPIN_UNREAD}" if sid != SHAPE else SPIN_UNREAD)
            elif turn is not None:
                turns[sid] = turn
        # the media section's bins, read now, landed with the
        # values; no section is every bin empty
        bins, media_notes = media_channels.read_bins(doc.get(MEDIA_KEY))
        notes += media_notes
        # a channel whose bin holds anything is the patch's, wired or not
        filled = [c for c, b in bins.items() if any(sid is not None for sid in b)]
        if spec is not None:
            entered = with_channels(spec, filled)
            if entered is not spec:
                spec, section = entered, entered.to_json()
        routes: list[Binding] = []
        for row in doc.get("routes") or []:
            b = Binding.from_json(row)
            if b.target in schema.RETIRED_IDS:
                continue
            if not is_continuous(b.scheme) or b.op not in MOD_OPS:
                notes.append(f"dropped {b.source} → {b.target} ({b.op}): not a performer row")
                continue
            # a route on a param no performer may drive — one saved before
            # it stopped being modulatable (a hands node's guide /
            # tethers) — is dropped with a note; the file is
            # not rewritten. An id this build lacks is kept (dormant). A row
            # on a meta param goes on to the referee, which drops it in its
            # own words, so a later save writes the file without it
            tp = reg.get(b.target)
            # (a macro's range is held by what this file's macros say, not the
            # ones loaded now: its row is kept, dormant if the pair differs)
            if (tp is not None and not tp.modulatable and not is_meta_id(b.target)
                    and range_macro(b.target) is None):
                notes.append(f"dropped {b.source} → {b.target}: not modulatable")
                continue
            routes.append(b)
        tags, tag_notes = listening.read(doc.get(listening.KEY))
        notes += tag_notes
        # no `desk` key: a fresh loadable patch's, the default patch layer; an
        # explicit [] is an empty one (every loadable patch control dark)
        if "desk" in doc:
            desk = [b for b in (Binding.from_json(row) for row in doc.get("desk") or [])
                    if b.target not in schema.RETIRED_IDS]
        else:
            desk = fresh_desk(table.profile)
        # the modifiers, read before the routes land — each
        # parsed now, so a route onto a ``mod:<n>`` lane no modifier
        # publishes is dropped with a note, like a route onto a param no
        # performer may drive
        mod_docs = []
        for d in doc.get(MODIFIERS_KEY) or ():
            if isinstance(d, dict) and isinstance(d.get("id"), str):
                mod_docs.append(d)
            else:
                notes.append("dropped a modifier entry in the patch: not an object with an id")
        mods: list[Modifier] = []
        for d in mod_docs:
            try:
                m = Modifier.from_json(d)
            except (ValueError, TypeError) as e:
                notes.append(f"dropped modifier {d.get('id')}: {e}")
                continue
            if any(x.id == m.id for x in mods):
                notes.append(f"dropped a second {m.id}")
                continue
            mods.append(m)
        have = {m.id for m in mods}
        kept_routes = []
        for b in routes:
            mid = modifiers.id_of(b.source)
            if b.head == modifiers.SCHEME and mid not in have:
                notes.append(f"dropped {b.source} → {b.target}: no modifier "
                             f"{mid or b.source}")
                continue
            kept_routes.append(b)
        routes = kept_routes
        # a bad subscriber raises before anything lands, and so does a route
        # scaled by anything but a shared meta param: the tool settles that
        for b in routes:
            if (why := routing.scale_refusal(b)) is not None:
                where = path.name if path is not None else "the patch"
                raise LibraryError(f"{where}: {why} — run {schema.MIGRATE_TOOL}. "
                                   "The file is untouched")
        held = routing.macros_of(doc.get("macros"))
        for m in held.values():
            m.subs = [s for s in m.subs
                      if (s.base if s.depth is None else s.depth[1]) not in schema.RETIRED_IDS]
        macros = {mid: m.to_json() for mid, m in held.items()}
        # the file parsed, nothing landed yet: one undo step for the whole
        # load, by whichever road it came (undo.py) — with
        # what is loaded now, so undoing it puts the earlier name back too
        undo.push_on(self.reg, f"load {doc.get('name') or (path.stem if path else 'patch')}",
                     load=True)
        # 1½. the graph lands first: its instances' params
        #     exist before their values do; the ids read for it are sorted now
        held_graph, held_values = gs.mark(), reg.snapshot(part="patch")
        # (the bins, which a landing that drops a channel takes with it)
        held_bins = self.media.to_json() if self.media is not None else None
        # (membership and every bank voice's values, before anything moves)
        held_mods = table.modifiers_doc(reg)
        held_banks = {s: b.doc() for s, b in self.banks().items()}
        # (the landing settles the groups still loaded — a refusal
        # puts them back, and the floor under their numbers)
        held_groups, held_high = copy.deepcopy(self.groups), self.group_high
        held_mode = self.node_mode          # (immutable, as the groups, below)
        # from here to the values landing, anything that raises puts the
        # graph that was there back, with its instances' values: a load is
        # refused whole, never half a graph
        try:
            gs.land(spec, section)
            # a load's delays start
            # empty — no trail of the loadable patch before in this one
            reset = getattr(gs.renderer, "reset_delays", None)
            if callable(reset):
                reset()
            # the modifiers and their params, landed with the
            # values: their entries are their params' values
            notes += table.set_modifiers(mods, reg)
            values.update(reg.snapshot(group=modifiers.GROUP))
            for scheme, ids in members.items():          # the banks
                self.banks()[scheme].set(ids)
            late: list[str] = []
            for pid, v in later.items():
                p = reg.get(pid)
                if p is None and is_channel_id(pid):
                    # a channel the patch does not have: its values are
                    # nothing anyone could see
                    continue
                if p is None and part_of_id(pid) == "shared_meta":
                    notes.append(f"{pid} is the meta controller's, ignored")
                elif p is None:
                    late.append(pid)
                elif part_of(p) == "shared_meta":
                    notes.append(f"{pid} is the meta controller's, ignored")
                elif part_of(p) != "patch" or not p.persist:
                    notes.append(f"{pid} is not part of a patch, ignored")
                else:
                    values[pid] = v
            values.update({k: v for k, v in unsaid(values).items() if k in reg})
            if late:
                unknown += late
                notes.append(f"{len(late)} unknown id(s): " + ", ".join(late[:4])
                             + ("…" if len(late) > 4 else ""))
            # 2. every patch param: the file's value, else the value its
            #    object was built with (`_fresh_of`, never a
            #    group's `default.json`)
            by_group: dict[str, dict[str, Any]] = {g: {} for g in PATCH_GROUPS}
            for pid, v in values.items():
                by_group[reg[pid].group][pid] = v
            landed: dict[str, Any] = {}
            for group in PATCH_GROUPS:
                fresh = {k: v for k, v in lib._fresh_of(group).items()
                         if k in reg and part_of(reg[k]) == "patch"}
                landed.update({**fresh, **by_group[group]})
            # a value that will not take (a hand-edited "fast" on a number)
            # must not leave half the look on this loadable patch and half on the
            # last: the state as it was goes back and the load is refused whole
            before = reg.snapshot(part="patch")
            try:
                self._restore(landed)
            except (ValueError, TypeError) as e:
                self._restore(before)
                raise ValueError(f"a value would not land ({e}); nothing loaded") from e
            # 2. and each shape's turn: set to the file's spin
            shapes = self._shapes()
            for sid, turn in turns.items():
                if sid in shapes:
                    shapes[sid].set_spin(*turn)
                    # (a load's spin holds no commit)
                    reg.forget_commits(tuple(f"{sid}.phase.{p}" for p in PLANES))
        except BaseException:
            if table.modifiers_doc(reg) != held_mods:     # the modifiers as they were
                table.set_modifiers(held_mods, reg)
            for scheme, ids in held_banks.items():        # the banks as they were
                bank = self.banks()[scheme]
                if bank.doc() != ids:
                    bank.set(ids)
            if gs.mark() != held_graph:          # the graph as it was
                gs.put(held_graph)
            if held_bins is not None and self.media is not None:   # …and its bins
                self.media.from_json(held_bins)
            # then every value as it was — the graph instances', and a bank
            # voice's that the load removed and the line above re-added
            # fresh (`held_values` was taken before `bank.set`): a refused
            # load leaves LFO 5's depth where it stood, not at its default
            self._restore({k: v for k, v in held_values.items() if k in reg})
            self.groups, self.group_high = held_groups, held_high
            self.node_mode = held_mode
            raise
        # 2¼. where the view is inside each shape's fractal: the
        #     file's, for the shape it landed on; none, the top — a dive means
        #     something only under the camera it was made with
        for sid in self._shapes():
            dive_note = self._land_dive(shape_state(doc, sid).get(DIVE_KEY), sid)
            dive_note = self._land_dive_turn(shape_state(doc, sid).get(DIVE_TURN_KEY),
                                             sid) or dive_note
            if dive_note:
                notes.append(f"{sid}: {dive_note}" if sid != SHAPE else dive_note)
            more = self._land_fractal(shape_state(doc, sid).get(FRACTAL_KEY), sid)
            notes += [f"{sid}: {n}" for n in more] if sid != SHAPE else more
        # 2½. the bins: each channel opens what its slot names at
        #     the next frame's poll
        media = self.media
        if media is not None:
            media.set_bins(bins)
        # 3. every performer row replaced; the referee keeps the first. A
        #    row on a node's setting no performer may drive (a hands node's
        #    guide), whose param the graph declared only now, is dropped as
        #    one on any other setting is
        kept = []
        for b in routes:
            tp = reg.get(b.target)
            if tp is not None and not tp.modulatable and is_node_param(b.target):
                notes.append(f"dropped {b.source} → {b.target}: not modulatable")
                continue
            kept.append(b)
        routes = kept
        table.set_routes(routes)
        notes += [f"dropped {b.source} → {b.target}: {why}" for b, why in table.dropped]
        # 3½. the listening tags replaced, and matched against this Mac's inputs
        #     as they stand; one on a param no performer may drive is dropped
        #     as a route is, one on a param this build lacks kept, dormant
        kept_tags = []
        for t in tags:
            tp = reg.get(t.param)
            if (tp is not None and not tp.modulatable and not is_meta_id(t.param)
                    and range_macro(t.param) is None):
                notes.append(f"dropped the listening tag on {t.param}: not modulatable")
                continue
            kept_tags.append(t)
        notes += table.set_tags(kept_tags)
        table.match_load()
        # 4. the desk's patch layer replaced; the layer drops to it
        #    and the MIDI adapter redraws, the faders' catch cleared
        self.desk_notes = table.set_desk(desk)
        notes += self.desk_notes
        # 5. the macros replaced, their base subscribers landed now from the
        #    macro bases step 2 put down — the macro is the scene-setter of
        #    record, so its subscriber's value stands over `values`; a base
        #    subscriber on a shared meta param is dropped with a note
        notes += table.set_macros(macros, reg)
        self.router.follow_macros(force=True)
        # 5½. a load is a new look, not a change of shape: no shape morphs in,
        #     from the form the file saved or the one a macro then chose
        for st in self._shapes().values():
            st.settle_morph()
        self.note = str(doc.get("note") or "")
        # 6. each patch group's strip clean against what landed, naming
        #    no module preset (the labels are retired)
        for group in PATCH_GROUPS:
            if group in NO_MODULE:
                continue
            lib.label(group, None)
        # 6¼. the bus cuts: the file's, else every cable standing
        self.bus = BusCuts.read(doc.get(BUS_KEY))
        # 6½. where the GRAPH page's nodes sit: none is the
        #     automatic layout; an entry that is not a name and two numbers
        #     is dropped with a note
        self.layout, bad = read_positions(doc.get(LAYOUT_KEY))
        gave_layout(self)
        if bad:
            notes.append(f"layout: {bad} entr{'y' if bad == 1 else 'ies'} unreadable, ignored")
        #     and its groups — a member the graph does not
        #     hold left out, said, a group left empty dropped; no key is no
        #     group (`schema.groups_of`)
        raw_groups = schema.groups_of(doc)
        self.groups, group_notes = read_groups(raw_groups, self._held_canvas(), self._groupable)
        notes += group_notes
        #     and the floor under the next group's number: every id the file
        #     named, kept or dropped (an id is never handed out twice)
        self.group_high = max((group_number(g.get("id")) for g in raw_groups
                               if isinstance(g, dict)), default=0)
        #     and what its controllers point at; a node the
        #     graph does not have is left out, said; no key is nothing pointed
        mode, mode_notes = nodemode.NodeMode.read(doc.get(NODE_MODE_KEY))
        canvas = self._pointable()
        notes += mode_notes + [nodemode.NODE_GONE.format(node=e.node.removeprefix("render:"))
                               for e in mode.entries if e.node not in canvas]
        self.node_mode = mode.kept_in(canvas)
        # 7. the notes, for the panel
        self.notes = notes
        self.loads += 1                     # (a patch landed here, pose and all)
        self._warn(str(doc.get("name") or (path.stem if path else "patch")))
        return unknown

    def point_node_mode(self, player: int, controller: str, node: str) -> str | None:
        """Player `player`'s `controller` on `node`, one undo step, the dot lit
        (an edit of the loadable patch); another node just switches. Why
        not (the words), when the loadable patch does not have `node`."""
        if node not in self._pointable():
            return nodemode.NODE_GONE.format(node=node.removeprefix("render:"))
        if self.node_mode.of(player, controller) != node:
            undo.push_on(self.reg, "node mode", load=True)
            self.node_mode = self.node_mode.pointing(player, controller, node)
        return None

    def leave_node_mode(self, player: int, controller: str) -> None:
        """That controller off its node, as an edit too."""
        if self.node_mode.of(player, controller) is not None:
            undo.push_on(self.reg, "leave node mode", load=True)
            self.node_mode = self.node_mode.leaving(player, controller)

    def pointable(self, node: str) -> bool:
        """May node mode point at canvas node `node` (`_pointable`)?"""
        return node in self._pointable()

    def node_params(self, node: str) -> list[str]:
        """The registry ids under canvas node `node`, for `nodemode.fillable`: the
        panel's list (`graphview.param_ids`), read off the section, so the rows do
        not wait for a panel to have drawn."""
        # (no canvas node is a copy — an effect's slots are its own
        # node's, under its one set of knobs)
        return graphview.param_ids(self.reg, node)

    def document(self, name: str) -> dict:
        """The live state as a loadable patch document, named — what a save writes."""
        # every save is the newest schema, in today's words — both Macs run
        # the same build, so nothing is written down for an older one
        doc: dict[str, Any] = {"schema": SAVE_SCHEMA, "name": name}
        if self.note:
            doc["note"] = self.note
        table = self.router.table
        # the graph the loaded patch carried: the
        # wired frame the load or the GRAPH page landed; with
        # none landed (nothing loaded yet) the empty frame the renderer
        # draws for none (`graph.EMPTY`), black, so what a save writes is
        # what was drawn
        gs = self._graph_section()
        section = gs.free_doc()
        if section is None:
            section = read_graph({FRAME_KEY: WIRED_FRAME}).to_json()
        doc[GRAPH_KEY] = copy.deepcopy(section)
        # a bank's membership, only where it is not the default —
        # a loadable patch of four LFOs writes the file it always did
        for bank in self.banks().values():
            if bank.doc() != list(bank.DEFAULT):
                doc[bank.KEY] = bank.doc()
        values = self._values()
        # an effect exists only where the section names it
        # — the values of one it does not (a meta controller's, before any graph
        # landed) are not the loadable patch's
        held = schema.section_effects(doc[GRAPH_KEY])
        values = {k: v for k, v in values.items()
                  if schema.effect_of(k) in (None, *held)}
        doc.update(values=values,
                   # (not a row a hot reload left standing on a meta param)
                   routes=[b.to_json() for b in table.routes()
                           if meta_row_refusal(b) is None],
                   **self._modifiers_part(name),
                   **self._desk_part(name), macros=table.macros_doc(),
                   **{UNITS_KEY: dict(UNITS)})
        # the listening tags, never what they matched; a patch with none writes none
        if table.tags:
            doc[listening.KEY] = [t.to_json() for t in table.tags]
        # the bus cuts, when any cable is cut
        bus = self.bus.to_json()
        if bus:
            doc[BUS_KEY] = bus
        layout = written_layout(self)
        if layout:                      # a loadable patch with none writes none
            doc[LAYOUT_KEY] = {k: list(layout[k]) for k in sorted(layout)}
        # the groups, after the layout, each of what the
        # loadable patch still holds; a loadable patch with none writes none (the schema is
        # the newest schema either way)
        groups = self.live_groups()
        if groups:
            doc[GROUPS_KEY] = groups

        # a loadable patch that points at nothing writes nothing
        if self.node_mode:
            doc[NODE_MODE_KEY] = self.node_mode.to_json()
        # the channels' bins
        media = self.media
        if media is not None:
            doc[MEDIA_KEY] = media.to_json()
        # each shape's state, last: its spin — every save (the migration's
        # resave takes it back out of a file that had none:
        # `headless.resave`) — and, a fractal, its settings and where a view
        # inside it is
        state: dict[str, Any] = {}
        for sid, shape in self._shapes().items():
            own: dict[str, Any] = {SPIN_KEY: self._spin(shape)}
            frac = self._fractal_part(sid)
            if frac is not None:
                own[FRACTAL_KEY] = frac
            dive = self._dive_part(sid)
            if dive is not None:
                own[DIVE_KEY] = dive
            D = fractal.dive_turn(shape)
            if not np.array_equal(D, np.eye(3)):
                own[DIVE_TURN_KEY] = [float(x) for x in D.ravel()]
            state[sid] = own
        if state:
            doc[STATE_KEY] = state
        return doc

    def _fractal_part(self, sid: str) -> dict | None:
        """Shape `sid`'s fractal settings as a loadable patch keeps them: while
        its shape (the param's base) is a fractal, or while any is not the
        fractal's own (they apply once it is one); else None."""
        reg = self.reg
        p = reg.get(f"{sid}.form")
        ids = fractal_ids(sid)
        if p is None or not all(pid in reg for pid in ids.values()):
            return None
        got = {k: round(float(reg[pid].base), 6) for k, pid in ids.items()}
        if fractal.spec_of(int(p.base)) is None and got == FRACTAL_OWN:
            return None
        return got

    def _fractal_parts(self) -> dict:
        """Every shape's `_fractal_part`, by its id: what the dirty dot reads."""
        return {sid: self._fractal_part(sid) for sid in self._shapes()}

    def _land_fractal(self, doc, sid: str) -> list[str]:
        """The file's fractal settings onto shape `sid`'s params, the fractal's
        own where it names none — a look without the key draws as it always
        did. A value that is not a number is refused and one outside its range
        held to it, each said."""
        reg = self.reg
        ids = fractal_ids(sid)
        if not all(pid in reg for pid in ids.values()):
            return []
        doc = doc if isinstance(doc, dict) else {}
        notes = []
        for k, pid in ids.items():
            v = doc.get(k, FRACTAL_OWN[k])
            if (isinstance(v, bool) or not isinstance(v, (int, float))
                    or not math.isfinite(v)):
                notes.append(f"the fractal's {k} would not read; its own instead")
                v = FRACTAL_OWN[k]
            p = reg[pid]
            held = min(max(float(v), float(p.lo)), float(p.hi))
            if held != float(v):
                notes.append(f"the fractal's {k} {v} held to {held:g}, its range's end")
            p.set(held)
        return notes

    def _shapes(self) -> dict[str, Any]:
        """Every shape node's state in this deck's store, by node id in
        number order (read by its methods: a hot reload of `view`
        re-classes it)."""
        store = node_store(self.reg)
        got = {sid: st for sid, st in store.items()
               if store_kind(sid) == SHAPE_KIND and callable(getattr(st, "saved_spin", None))}
        return dict(sorted(got.items(), key=lambda kv: int(kv[0].rpartition(".")[2])))

    def _view_dive(self, sid: str) -> tuple[Any, Any] | None:
        """Shape `sid`'s state and its dive (`fractal.Dive`, read by its
        fields: a hot reload leaves the live one an older class); None with no
        such shape."""
        shape = self._shapes().get(sid)
        dive = getattr(shape, "dive", None)
        ok = isinstance(getattr(dive, "path", None), list) and hasattr(dive, "inside")
        return (shape, dive) if ok else None

    def _dive_part(self, sid: str) -> dict | None:
        """Shape `sid`'s dive as a loadable patch keeps it, None while the
        view is not inside its fractal."""
        vd = self._view_dive(sid)
        # (inside, or gone into a cell: a deck off air re-roots without the
        # on-air crossing, so its dive has a path and no `inside` of its own)
        if vd is None or not (vd[1].inside or vd[1].path):
            return None
        if fractal.spec_of(vd[0].form) is None:
            return None
        return vd[1].to_json(SHAPES[int(vd[0].form)].name, float(vd[0].pose.position[3]))

    def _land_dive(self, doc, sid: str) -> str:
        """The file's dive onto shape `sid`'s (`fractal.Dive.from_json`): the
        top when it names none; what was refused, said. The place along the
        fourth axis it carries goes onto the shape's pose while it lands
        inside, else that place is 0."""
        vd = self._view_dive(sid)
        if vd is None:
            return ""
        said = self._dive_into(doc, sid, *vd)
        fractal.set_w(vd[0], fractal.w_of(doc) if vd[1].inside else 0.0)
        return said

    def _land_dive_turn(self, doc, sid: str) -> str:
        """The file's space turn onto shape `sid` (`ShapeState.dive_turn`)
        while its dive landed inside, else the identity; one that is no turn
        is refused, said."""
        vd = self._view_dive(sid)
        if vd is None or not hasattr(vd[0], "dive_turn"):
            return ""
        shape, dive = vd
        shape.dive_turn = np.eye(3)
        if doc is None or not dive.inside:
            return ""
        D = (np.asarray(doc, dtype=np.float64).reshape(3, 3)
             if isinstance(doc, list) and len(doc) == 9
             and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                     and math.isfinite(x) for x in doc) else None)
        if (D is None or not np.allclose(D @ D.T, np.eye(3), atol=1e-6)
                or np.linalg.det(D) <= 0.0):
            return "the saved dive's turn is no turn; the space unturned"
        shape.dive_turn = D
        return ""

    def _dive_into(self, doc, sid: str, shape, dive) -> str:
        # the shape drawn now, or the one this load landed (the param's base:
        # a route may hold the live shape elsewhere) — a dive is saved for the
        # shape drawn, and lands on whichever of the two it names
        live = int(shape.form)
        p = self.reg.get(f"{sid}.form")
        landed = int(p.base) if p is not None else live
        named = doc.get("shape") if isinstance(doc, dict) else None
        if named is not None and fractal.spec_of(live) is not None and SHAPES[live].name == named:
            said = dive.from_json(doc, named)
            if dive.inside:
                dive.shape = live
            return said
        if fractal.spec_of(landed) is None:
            dive.reset()
            return ""
        said = dive.from_json(doc, SHAPES[landed].name)
        if dive.inside and landed != live:
            dive.reset()
            return (f"the saved dive is for {SHAPES[landed].name}, but a route holds the "
                    f"shape on {SHAPES[live].name}; starts at the top")
        if dive.inside:
            dive.shape = landed
        return said

    def banks(self) -> dict:
        """The router's modulator banks by scheme; none on a
        router that steps none (the tests' bare ones). Public:
        GRAPH's spawn reads them for its `patches.Host`."""
        banks = getattr(self.router, "_banks", None)
        return banks() if callable(banks) else {}

    @staticmethod
    def _spin(shape) -> dict[str, Any]:
        """A shape's spin, its state's `spin`: the pair of quaternions it is
        drawn at (`ShapeState.saved_spin`) and a compound shape's layers'
        (`saved_layers`)."""
        out: dict[str, Any] = {half: [spin_number(x) for x in q]
                               for half, q in zip(SPIN_HALVES, shape.saved_spin(), strict=True)}
        layers = [{"spin": float(f), "flat": bool(flat), "ql": [spin_number(x) for x in ql],
                   "qr": [spin_number(x) for x in qr]}
                  for f, flat, ql, qr in shape.saved_layers()]
        if layers:
            out[SPIN_LAYERS] = layers
        return out

    def _values(self) -> dict[str, Any]:
        """The loadable patch's `values`: every performance base but the modifiers'
        params, which their entries hold (so a file saved here loads on an
        older build with no unknown id)."""
        # (a fractal's settings are the `fractal` key's, `_fractal_part`)
        values = {k: v for k, v in self.reg.snapshot(part="patch").items()
                  if not k.startswith(modifiers.PREFIX) and not is_fractal_id(k)}
        return _grip_unless_used(values, getattr(self.reg, "grip", None))

    def _modifiers_part(self, name: str | None = None) -> dict:
        """What a save writes for the modifiers: ``{"modifiers": entries}``
        after the routes, or nothing when there are none."""
        own = self.router.table.modifiers_doc(self.reg)
        return {MODIFIERS_KEY: own} if own else {}

    def _graph_section(self) -> GraphSection:
        """The graph section's lander; made here for a `LoadedPatch` made
        before it had one (a hot reload re-classes, never re-inits)."""
        gs = self.__dict__.get("graph")
        if gs is None:
            gs = self.graph = GraphSection(self.reg)
            gs.on_land = self.settle_groups
            gs.groups_of = self
        return gs

    def parts(self) -> tuple:
        """The loaded patch's parts, as `patches.lift` reads them
        (*save as patch*): the landed section (`GraphSpec`, None with none),
        the table (`routing.Bindings`: its routes, patch-layer desk,
        modifiers, macros), the registry's snapshot of the performance
        params (a modifier's params among them) and the GRAPH page's
        layout. Reads only."""
        return (getattr(self._graph_section(), "spec", None), self.router.table,
                self.reg.snapshot(part="patch"),
                written_layout(self))

    def _held_canvas(self) -> set[str]:
        """The GRAPH canvas ids the loaded patch holds that a
        group may name — its section's render nodes (``render:acid.2``), its
        modifiers, its LFOs and envelopes (the bank's ids; with no bank —
        a test's bare router — the voices the registry holds, the canvas's
        own rule, `graphview.bank_ids`: never an id nothing holds) and the
        eight macros."""
        spec = getattr(self._graph_section(), "spec", None)
        held = {f"render:{n}" for n in patches.spec_names(spec)}
        held |= {m.id for m in getattr(self.router.table, "modifiers", ())}
        banks = self.banks()
        for scheme in ("lfo", "env"):
            bank = banks.get(scheme)
            ids = bank.doc() if bank is not None else graphview.bank_ids(None, self.reg, scheme)
            held |= {f"{scheme}.{n}" for n in ids}
        held |= {f"macro.{n}" for n in range(1, patches.MACROS + 1)}
        return held

    def _pointable(self, held: set[str] | None = None) -> set[str]:
        """The canvas ids node mode may point at: what a group may name
        (`held`, `_held_canvas`), and the nodes with params every loadable patch has
        and no group holds: the sequencer, the patch's media channels. A
        node with no params here is `nodemode.enter_refusal`'s."""
        media = self.media
        letters = media.channels if media is not None else ()
        return (self._held_canvas() if held is None else held) | {
            graphview.SEQ, *(f"render:{channel_name(c)}" for c in letters)}

    @property
    def node_mode(self) -> nodemode.NodeMode:
        """What this loadable patch's controllers point at. By `__dict__`, as
        `groups`: a `LoadedPatch` from before a hot reload has none, and points at nothing."""
        d = self.__dict__
        if "_node_mode" not in d:
            d["_node_mode"] = nodemode.NodeMode()
        return d["_node_mode"]

    @node_mode.setter
    def node_mode(self, value: nodemode.NodeMode) -> None:
        self.__dict__["_node_mode"] = value

    def _groupable(self, ids: list[str]) -> tuple[set[str], list[str]]:
        """Of canvas ids `ids`, those a group may hold and the
        words for the rest (`patches.groupable`: any node the loadable patch saves)."""
        members, refused = patches.groupable(getattr(self._graph_section(), "spec", None),
                                          self.router.table, ids)
        return set(members.canvas()), refused

    @property
    def groups(self) -> list[dict]:
        """The GRAPH page's groups, the live list. Assigning
        raises `group_high` to the highest number assigned, so a
        number is never handed out twice however the list arrived — a
        load, a mark put back, a test's own entries."""
        d = self.__dict__
        if "_groups" not in d:                  # (an instance from before the property)
            d["_groups"] = d.pop("groups", [])
        return d["_groups"]

    @groups.setter
    def groups(self, value) -> None:
        groups = list(value or ())
        self.__dict__["_groups"] = groups
        top = max((group_number(g.get("id")) for g in groups if isinstance(g, dict)), default=0)
        self.group_high = max(self.__dict__.get("group_high", 0), top)

    def settle_groups(self) -> None:
        """Membership updated at once. Every
        member the loadable patch no longer holds (`_held_canvas`: a render node
        the section just landed without, a modifier or a voice just removed)
        is taken out of its group's list, in place, and a group left with
        none is taken out of the list — in the same operation that removed
        the node, so the next draw and the next save find the lists already
        right. Hung on the mechanisms, not the callers: the graph section's
        `on_land`, the table's `on_modifiers`, each bank's `on_change`.
        A node mode on a node that went lets go there too."""
        groups, mode = self.groups, self.node_mode
        if not groups and not mode:
            return
        held = self._held_canvas()
        if mode:
            self.node_mode = mode.kept_in(self._pointable(held))
        if not groups:
            return
        for g in list(groups):
            nodes = g.get("nodes") or []
            left = [cid for cid in nodes if cid in held]
            if len(left) == len(nodes):
                continue
            if left or g.get("devices"):           # (a group of devices alone stands)
                g["nodes"] = left
            else:
                groups.remove(g)

    def live_groups(self) -> list[dict]:
        """The groups as a save writes them — each member the
        loadable patch no longer holds left out, a group left with none left out —
        in the file's key order. The lists are kept so as the
        nodes go (`settle_groups`); this stays the save's own guard."""
        groups = getattr(self, "groups", None) or []
        if not groups:
            return []
        held = self._held_canvas()
        out = []
        for g in groups:
            nodes = [cid for cid in g.get("nodes", ()) if cid in held]
            if nodes or g.get("devices"):           # (a group of devices alone stands)
                out.append(group_entry({**g, "nodes": nodes}))
        return out

    def _desk_part(self, name: str | None = None) -> dict:
        """What a save writes for the desk: ``{"desk": rows}``, the whole
        patch layer (the desk templates are retired)."""
        return {"desk": desk_json(b for b in self.router.table.desk()
                                  if meta_row_refusal(b) is None)}

    def signature(self) -> tuple:
        """What the strip's dirty dot compares: the performance bases, the
        performer rows, the desk's patch layer and the macros, each as it
        would be written — and the graph section (None for a
        loadable patch with none, so a file from before it is never dirty)."""
        table = self.router.table
        # (in the free graph's words, so a change to the run alone
        # — which a pre-33 section says in values — dirties the loadable patch too)
        section = self._graph_section().free_doc()
        return (self._values(),
                json.dumps([b.to_json() for b in table.routes()]),
                table.tags,
                json.dumps(desk_json(table.desk()), sort_keys=True),
                json.dumps(table.macros_doc(), sort_keys=True),
                None if section is None else json.dumps(section, sort_keys=True),
                table.modifiers_doc(self.reg),
                # an LFO added or removed
                {s: b.doc() for s, b in self.banks().items()},
                # a node moved on the GRAPH page; none, no part
                json.dumps(written_layout(self) or None, sort_keys=True),
                # a bin entry assigned or cleared
                None if self.media is None else json.dumps(self.media.to_json()),
                # a group made, opened, renamed or taken apart
                json.dumps(getattr(self, "groups", None) or None, sort_keys=True),
                # a bus cable cut or joined on GRAPH
                json.dumps(self.bus.to_json(), sort_keys=True),
                # a controller pointed at another node (an edit)
                self.node_mode,
                # each shape's fractal settings, while it is one
                json.dumps(self._fractal_parts(), sort_keys=True))

    # ---- internals ----

    def _warn(self, name: str) -> None:
        """The strip's warning line: the load's first note."""
        if self.notes:
            more = f" (+{len(self.notes) - 1} more)" if len(self.notes) > 1 else ""
            self.lib.say(warning=f"patch {name}: {self.notes[0]}{more}")

    def _landed(self, name: str | None) -> None:
        """The library's load hook: the bank lights the slot that names
        what just loaded, whichever road it came in by (the strip, an F-key,
        a file edited on disk); a loadable patch the bank does not name lights none.
        A save lands here too: either way the loadable patch is no longer `unsaved`."""
        self.unsaved = False
        self.lib.meta_state.follow()
        for fn in getattr(self, "listeners", ()):
            try:
                fn(name)
            except Exception as e:  # noqa: BLE001 — a listener must not fail a load
                # the library's warning line, never `note` (the loadable patch's own,
                # saved back into the file)
                self.lib.say(warning=f"patch listener: {type(e).__name__}: {e}"[:160])



def device_knob(k: int, target: str) -> Binding:
    """Device knob `k` (1–8) on the patch layer: absolute, ring feedback —
    the row the factory map gives a knob (apc40._cc)."""
    return Binding.from_json(apc40._cc(target, apc40.DEVICE_KNOBS[k - 1], layer="preset"))


def track_fader(k: int, target: str) -> Binding:
    """Track fader `k` (S1–S8) on the patch layer: absolute,
    soft pickup, no light — the row the factory map gives a fader under
    SHIFT (apc40._cc with ring 0), on this loadable patch's target."""
    return Binding.from_json(apc40._cc(target, apc40.CC_FADER, apc40.TRACK_FADERS[k - 1],
                                       ring=0, layer="preset"))
