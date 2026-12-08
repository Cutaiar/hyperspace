"""The deck: one look's objects, built in one order.

A `Deck` bundles what is "per deck": the registry (`reg`), the view state
(`view`), the binding table (`table`), the router and the sources it reads
(`sources`), the three modulator banks (`lfos`, `envs`, `seq`), the loadable
patches and their graph section (`loaded_patch`, `loaded_patch.graph`), the
learn, the undo and the marks it restores through, and — in the app, never
headless — the renderer, and the clock the banks step on. `app.main` builds
the first deck, and `app.Host` and `ui.Panel` keep their flat handles,
assigned from it.

`Deck.build` holds the lines of `app.main` from the view state to
`undo.install` in their order, which is the registry's order (what
`library.attach` calls "default") and the attach order. Where `main`
builds a meta controller object between two deck lines — the hands' setup, the
outputs' params, the panel, the devices — `build` calls the caller's hook
at that very place (the meta controller's own wiring that declares no param, such as
the library's band hooks, stays with the caller, before `build`), so the headless rig (`tests/support/undo.boot`) and the
app run the same lines and cannot drift apart. A hook the caller leaves
out is a step that meta controller does not have.

`Deck.targets()` is the deck itself and then the hot-reload tuples for
these objects; `main` hands the reloader the deck's and then the meta
controller's. A save of this file re-classes
the live deck, and a field added to `Deck` with a default is back-filled
on it (`hotreload._backfill_dataclass`); but `build` does not re-run, so
what a new field should hold on a running deck arrives only with a
restart, and a change that adds one says "restart".

`Deck.beside` builds a second deck beside the first over the same meta
controller, sources and clock, with a renderer on the same context; nothing
points at it — no controller, no page, no undo — and it writes no file.
`Mix` holds `output.xfade` (`register_xfade`) and `Fade` runs it: at 0
nothing of deck 2 is drawn; above 0 deck 2's renderer draws every output
into a frame texture at that output's size, which the on-air deck's pass
mixes in before the dim (`Renderer.mix_pass`), and the one dream worker is
lent to it. A raise in deck 2's draw leaves the on-air deck's picture alone
and is said on `Fade.error`.

`MetaController` owns the two decks and every holder's pointer
(`pointer.Pointer`). Undo is split: a stack per deck, scoped to its loadable
patch (`in_patch`), and one for the meta controller (`meta_stack`), so
three. The players (`players.Players`) say where a controller's pointer goes:
a controller's pointer goes where its player's duty says.

The crossfader is a DJ mixer's, with no swap: `output.xfade` 0 is deck 1
alone, 1 deck 2 alone, and on air is whichever the fader is closer to
(`MetaController.follow_fader`, `MIDDLE`). `Fade` mixes the other deck over the
one on air by `Fade.k`, the other's share. Two verbs, and no others: the
crossfade, by hand or timed (`crossfade`, `tick`), and `copy_on_air`.
`app.frame` ticks the meta controller first, the desk's crossfader is
`output.xfade`, and GRAPH's head has both verbs and which deck the panel is
on. A bank verb from a row never changes what is on air: it loads off air
(`row_load`). Every change of stack latches the stack you come to (`undo`'s
latch).
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, field, fields, replace
from typing import Any

import numpy as np

from . import envelope, fractal, geometry, grip, lfo, poi, sequencer, tempo, totem
from . import undo as undos
from .fx import FxState
from .graph import effect_of, wire_node_kind
from .learn import Learn
from .library import DeckInstall, Marks, MetaMarks
from .loadable import LoadedPatch
from .media import channels as media_channels
from .outputs import Offscreen, OutputDraw, preview_size
from .params import (
    MetaRegistry,
    Registry,
    analyzer_node_ids,
    build_registry,
    declare_analyzer_node,
    drop_analyzer_node,
    part_of,
    store_kind,
)
from .players import THERE, UNPLUGGED, Duty, Players
from .pointer import Pointer, deck_number
from .routing import Bindings, Router, Sources
from .view import SHAPE_KIND, InstancesState, PatternState, ShapeState, ViewState, shape_of


def _unseen(shape) -> None:
    """After an undo or redo restores the shape's placement: its dive
    takes it as it is on the next step, not as a zoom about the middle of the
    screen since the view it last saw."""
    d = getattr(shape, "dive", None)
    if d is not None:
        d.seen = None


class AnalyzerNodes:
    """A deck's analyzer nodes: what its loaded patch's graph holds of kind
    ``analyzer`` (`graph.AnalyzerAt`), each run for this deck and only this
    deck, with its params in this deck's registry.

    The graph section hands it the nodes at every landing (`settle`: a load,
    an undo of one, a GRAPH edit). A node it did not hold is added
    (`audio.AudioEngine.add_analyzer` with this deck's `owner`, as
    `Deck.add_analyzer` does, and `params.declare_analyzer_node`); one it
    holds whose source, taps or name moved is updated in place, its
    trackers and tuning kept; one the graph no longer holds is dropped, its
    lanes and params with it. Its params are patch params ``band.<id>.*``:
    saved in the loadable's `values`, landed layout first, under the deck's
    undo, route targets. A node's layout landing a new band count rebuilds
    its block (`relayout`), and so does a band added or removed through the
    desk's controls (`moved`, which the meta registry calls when the engine
    says its analyzers changed).

    `audio` is the meta controller's engine; None (a stand-in deck, or deck 2
    before `Deck.beside` hands it the first deck's) runs nothing: each node
    is then a `Listener` the engine does not hold, so its params are there
    to load and save. `owner` is the deck's router's lane layer
    (`Deck.analyzer_owner`)."""

    def __init__(self, reg, owner, audio=None):
        self.reg = reg
        self.owner = owner
        self.audio = audio
        self.held: dict[str, Any] = {}        # node id → its `audio.Listener`
        self.versions: dict[str, int] = {}    # node id → the layout its params were declared at
        reg.on_analyzers = self.moved
        reg.analyzer_nodes = self              # how the desk finds a node's deck (`Control.home`)

    def settle(self, nodes) -> None:
        """Make the deck's analyzers exactly `nodes` (`graph.AnalyzerAt`s), in
        their order."""
        want = {a.id: a for a in nodes}
        for ident in [i for i in self.held if i not in want]:
            self.drop(ident)
        for a in nodes:
            lst = self.held.get(a.id)
            taps = list(a.taps)
            if (lst is None or (lst.source, list(lst.taps), lst.name) != (a.source, taps, a.name)
                    or (self.audio is not None and lst is not self._engine_has(a.id))):
                lst = self._run(a.id, a.source, taps, a.name)
            if (self.versions.get(a.id) != lst.chain.layout_version
                    or not analyzer_node_ids(self.reg, a.id)):
                self._declare(a.id)

    def drop(self, ident: str) -> None:
        """Node `ident` gone: its analysis stops, its lanes leave this deck,
        its params leave its registry."""
        self.held.pop(ident, None)
        self.versions.pop(ident, None)
        if self.audio is not None:
            self.audio.drop_analyzer(ident, owner=self.owner)
        drop_analyzer_node(self.reg, ident)

    def relayout(self, ident: str) -> None:
        """Node `ident`'s bands changed by a layout landing: through the
        engine (which rebuilds the desk's controls and asks `moved`), else
        its block at once."""
        if self.audio is not None:
            self.audio.analyzers_changed()
        if ident in self.held and self.versions.get(ident) != self.held[ident].chain.layout_version:
            self._declare(ident)

    def moved(self) -> None:
        """The engine's analyzers changed: rebuild the block of each node
        whose bands moved since it was declared."""
        for ident, lst in list(self.held.items()):
            if ident in self.versions and self.versions[ident] != lst.chain.layout_version:
                self._declare(ident)

    def _engine_has(self, ident: str):
        return None if self.audio is None else self.audio.held(self.owner).get(ident)

    def _run(self, ident: str, source: str, taps: list, name: str):
        if self.audio is not None:
            lst = self.audio.add_analyzer(ident, source, taps, name, owner=self.owner)
        else:
            from . import audio as audiomod
            lst = self.held.get(ident)
            if lst is None:
                lst = audiomod.Listener(ident, source, audiomod.parse_taps(taps), name,
                                        owner=self.owner)
            else:
                lst.source, lst.taps, lst.name = source, audiomod.parse_taps(taps), name
        self.held[ident] = lst
        return lst

    def _declare(self, ident: str) -> None:
        lst = self.held[ident]
        declare_analyzer_node(self.reg, lst, lambda: self.relayout(ident))
        self.versions[ident] = lst.chain.layout_version


class DiveFrame:
    """What an undo step holds beside the shapes' placements (`undo.Undo`'s
    `beside`), for each shape node by its id: its dive framing
    (`fractal.Dive.frame`), the pans made inside a fractal, which no param
    holds, and which life of the dive it was (`Dive.lives`). Put back only
    when a restore writes a placement, so an undone pan takes its framing
    with it and an unrelated edit leaves the framing alone."""

    def __init__(self, view):
        self.view = view            # the deck's `view.ViewState`: its shapes, read each time

    def _shapes(self) -> dict:
        nodes = getattr(self.view, "nodes", {})
        return {sid: st for sid, st in sorted(nodes.items())
                if store_kind(sid) == SHAPE_KIND and getattr(st, "dive", None) is not None}

    @property
    def ids(self) -> tuple[str, ...]:
        """Every shape's placement params a dive moves (`fractal.place_ids`)."""
        return tuple(pid for sid in self._shapes() for pid in fractal.place_ids(sid))

    @staticmethod
    def _take(shape):
        d = getattr(shape, "dive", None)
        fr = getattr(d, "frame", None)
        if fr is None:
            return None
        path = getattr(d, "path", [])
        turn = getattr(shape, "dive_turn", None)
        return {"frame": tuple(float(x) for x in fr), "lives": getattr(d, "lives", 0),
                # the space's own turn (`ShapeState.dive_turn`), which no param holds
                "dive_turn": None if turn is None else tuple(float(x) for x in
                                                             np.asarray(turn).ravel()),
                # (the rooted cell, cheaply: how deep and its last few levels)
                "cell": (len(path), tuple(path[-8:])),
                "diving": bool(getattr(shape, "frac_dive", 0.0))}

    def take(self):
        got = {sid: self._take(st) for sid, st in self._shapes().items()}
        got = {sid: v for sid, v in got.items() if v is not None}
        return got or None

    @staticmethod
    def _continues(then, now) -> bool:
        if not (isinstance(then, dict) and isinstance(now, dict)
                and then.get("lives") == now.get("lives")):
            return False
        return bool(now.get("diving")) or then.get("cell") != now.get("cell")

    @classmethod
    def continues(cls, then, now) -> bool:
        """Are the follows made between `then` and `now` a dive's own motion,
        to keep on a restore? Only within one dive (`lives`): across a load,
        another shape or the top a restore puts the camera back as it was. And
        not while the dive stands still in the same cell: there the follows
        were the edit's own (the zoom about the middle and its settle), the
        camera then and now are in one frame, and it goes back exactly. Any
        shape's dive that continues keeps the follows: only a dive moves a
        base by a follow, so another shape's bases have none to keep."""
        if not (isinstance(then, dict) and isinstance(now, dict)):
            return False
        return any(cls._continues(then[sid], now[sid]) for sid in then if sid in now)

    def put(self, doc, kept: bool = False, load: bool = False) -> None:
        """Each shape's framing back, and its dive told how to read the camera
        the restore wrote: `kept` (the same dive, the follows since kept), a
        restored zoom or turn is taken about the middle of the screen, as the
        edit it undoes was — so the cell lands back where it was — and a
        restored pan as it is; otherwise the whole camera as it is (`_unseen`).
        `load` (the restore undoes or redoes a load): each shape's space turn
        back too (`ShapeState.dive_turn`). Any other restore leaves it, so
        undoing an edit mid-dive never turns the space back."""
        doc = doc if isinstance(doc, dict) else {}
        for sid, shape in self._shapes().items():
            d = shape.dive
            own = doc.get(sid)
            fr = own.get("frame") if isinstance(own, dict) else None
            if fr is not None and len(fr) == 4:
                d.frame = np.array(fr, dtype=np.float64)
            turn = own.get("dive_turn") if isinstance(own, dict) else None
            if load and turn is not None and len(turn) == 9 and hasattr(shape, "dive_turn"):
                shape.dive_turn = np.array(turn, dtype=np.float64).reshape(3, 3)
            seen = getattr(d, "seen", None)
            if not kept or seen is None:
                _unseen(shape)
                continue
            # (the pan as it lands: a route on it writes the object at the next
            # `apply`, so the dive takes it then — `fractal.centre`, p None)
            d.seen = (seen[0], None, seen[2])


def in_patch(p) -> bool:
    """Is `p` a param of the loadable patch, what a `Deck`'s undo stack watches?
    A meta param is on the meta controller's stack (`meta_stack`)."""
    return part_of(p) == "patch"


@dataclass
class DeckHooksMade:
    """What the caller's hooks returned, as `Deck.build` called them: the
    meta controller's objects built between the deck's lines (the hands' setup, the
    outputs, the panel, the devices). `build` threads each to the hooks
    after it that take it, and fills this record when the caller hands
    one in (`made=`), so the caller keeps them without shared state."""

    hands: Any = None
    outputs: Any = None
    panel: Any = None
    devices: Any = None


@dataclass
class Deck:
    """One look and its controls.
    `renderer` is None on a headless deck (no GL)."""

    reg: Registry
    view: ViewState
    table: Bindings
    router: Router
    lfos: lfo.LFOs
    envs: envelope.Envelopes
    seq: sequencer.Sequencer
    # the tap-tempo clock the banks step on; the meta controller's one is
    # passed in (`build(clock=…)`) rather than one built per deck
    clock: tempo.Clock
    loaded_patch: LoadedPatch
    learn: Learn
    undo: undos.Undo
    marks: Marks
    renderer: Any = None
    # what the sources said this frame (routing_sources.Sources): the
    # router's shared half, the one the devices and the analyzer feed.
    # `build(sources=…)` hands a meta controller's one in, so two routers
    # read one feed
    sources: Sources | None = None
    # the meta controller's audio engine (audio.AudioEngine), which runs this
    # deck's own analyzers (`add_analyzer`); None on a stand-in deck
    audio: Any = None

    @property
    def graph(self):
        """The loadable patches' graph section (`loadable.GraphSection`)."""
        return self.loaded_patch.graph

    # ---- this deck's own analyzers ----
    # What a loaded patch's analyzers call when the patch lands or goes: the
    # engine runs them beside the environment's, their lanes are this deck's
    # (``lane@<id>`` in its router's own layer) and no other deck's rows read
    # them. An id is this deck's alone: deck 2 may hold a ``bass`` too.

    @property
    def analyzer_owner(self):
        """This deck as the audio engine's owner key: its router's own lane
        layer (`routing_sources.LaneLayer`), which is where the engine
        publishes its analyzers' lanes."""
        return self.router.lanes

    def add_analyzer(self, ident: str, source: str, taps=None, name: str = ""):
        """Run analyzer `ident` for this deck on `source` (a bus the engine
        has: an input's or an `audio-in` device's name, or ``audio``,
        ``mic``, ``file``, ``mix``) through `taps` (`audio.parse_taps`), or
        retune the one it has under that id; its `audio.Listener`. A new one
        starts from the trackers of a running analyzer with its source and
        taps (`AudioEngine._warm_start`). A ValueError for an id an analyzer
        may not have (`audio.id_refusal`), or with no engine."""
        if self.audio is None:
            raise ValueError("this deck has no audio engine to analyse with")
        return self.audio.add_analyzer(ident, source, taps, name, owner=self.analyzer_owner)

    def drop_analyzer(self, ident: str) -> None:
        """This deck's analyzer `ident` gone: its lanes leave this deck's
        rows at once (a shared ``lane@<id>`` reads through again)."""
        if self.audio is not None:
            self.audio.drop_analyzer(ident, owner=self.analyzer_owner)

    def drop_analyzers(self) -> None:
        """Every analyzer of this deck gone (its patch unloaded)."""
        if self.audio is not None:
            self.audio.drop_owner(self.analyzer_owner)

    def analyzers(self) -> list:
        """This deck's analyzers (`audio.Listener`), in the order added."""
        return [] if self.audio is None else self.audio.listed(self.analyzer_owner)

    @property
    def meta_reg(self) -> MetaRegistry | None:
        """The meta controller's params this deck's registry holds by reference
        (`params.MetaRegistry`): one for every deck."""
        return self.reg.meta_reg

    @property
    def meta_table(self):
        """The meta controller's half of the binding table this deck's table holds by
        reference (`routing.MetaTable`): the meta rows
        and `bindings.json`."""
        return self.table.meta_table

    @classmethod
    def build(cls, *, library, control, audio, table: Callable[[Registry], Bindings],
              renderer=None, media=None, restart: Callable[[], Any] | None = None,
              fx=None,
              clock: tempo.Clock | None = None, lfos: lfo.LFOs | None = None,
              sources: Sources | None = None,
              meta_reg: MetaRegistry | None = None,
              hands: Callable[[Registry], Any] | None = None,
              outputs: Callable[[Registry], Any] | None = None,
              panel: Callable[..., Any] | None = None,
              devices: Callable[..., Any] | None = None,
              made: DeckHooksMade | None = None,
              attach: bool = True, startup: bool = True, install: bool = True,
              on_air: bool = True,
              warm: bool = False) -> Deck:
        """`app.main`'s deck lines, in their order. `library`, `control`
        and `audio` (the audio engine) are the meta controller's, built and
        wired to each other first (`control.library`);
        `table(reg)` loads the binding table and declares the desk's
        params on `reg`. `renderer` (the app's; None headless) supplies the
        effects' state; headless, `fx` stands in for it (a fresh one when
        None) — given with a renderer it is a ValueError, since the
        renderer's state is the one it draws. Every hands node's state is
        the view's node store's, handed to the renderer by the loaded
        patch's graph. `media` is the channels' `MediaState`, `restart`
        the `app.restart` param's callback, `clock` / `lfos` a clock and
        an LFO bank to use in place of new ones, `sources` the shared
        sources the router reads (new ones when None) — their
        clock, when they have one, is the deck's unless `clock` is given,
        and a different `clock` is refused there. `meta_reg` is
        the meta controller's params (`params.build_meta`) this deck's registry
        follows; None: `build_registry` makes them. The hooks, each called
        where `main` builds that meta controller object, each returning what it made:
        `hands(reg)` the hands' setup, `outputs(reg)` the outputs' params
        and switches, `panel(reg, view, clock=, lfos=, envs=, seq=,
        output=)` the panel (its `ui.*` params, and its handles on what
        exists by then; `output` is what `outputs` returned), and
        `devices(reg, router, learn, panel=, hand_settings=)` the devices —
        before the startup loadable patch lands (`panel` and `hand_settings` are
        what those hooks returned). A hook left out passes None on; `made`
        (a `DeckHooksMade`) collects every hook's return for the caller.

        Three steps act on what there is one of in the process, and are
        switches so a second deck can leave them alone: `attach` (the
        library binds this registry, "default" is its state now),
        `startup` (the show's startup loadable patch lands on this deck) and
        `install` (this deck's undo is the one `undo.push` and the
        `edit.*` triggers reach). All three default on, as `main` has them;
        a second deck built beside the first passes all three False.
        `on_air`: this deck is the meta controller's lead — its `apply` lands the meta controller's
        params once a frame; a deck built beside it passes False. `warm`: build every shape's geometry
        on a background thread once the startup loadable patch has landed."""
        if renderer is not None:
            if fx is not None:
                raise ValueError("Deck.build: fx given with a renderer, whose own state "
                                 "the deck's params must drive")
            fx = renderer.fx.state
        # one clock for every deck: a clock other than the shared
        # sources' is refused before anything registers on it
        if (sources is not None and clock is not None and sources.clock is not None
                and clock is not sources.clock):
            raise ValueError("Deck.build: the sources step every bank on their own clock; "
                             "a different `clock` was given")
        library = library.base           # (a deck's own view, `Deck.beside`: the one library)
        on_deck = library.on_deck()      # this deck's bank and loadable patches
        s = ViewState()
        reg = build_registry(s, control, audio, on_deck.install,
                             fx=fx if fx is not None else FxState(),
                             media=media, restart=restart, meta_reg=meta_reg)
        beside = meta_reg is not None and not on_air    # a deck beside the first (`beside`)
        if on_air and reg.meta_reg is not None:
            # (the deck on air lands the meta controller's params —
            # named, never "whichever registry followed first")
            reg.meta_reg.on_air_reg = reg
        made = made if made is not None else DeckHooksMade()
        if hands is not None:
            made.hands = hands(reg)            # before attach: "default" includes them
        # the tap-tempo clock (tempo.py, the meta controller's) and the LFO
        # bank (lfo.py: a new patch's, none, up to 16, each LFO's knobs params
        # a loadable patch carries); the bank starts as a new patch does, so
        # the first LFO added is LFO 1
        # one clock for every deck: shared sources that have
        # one bring it, and the router refuses any other (`Router.use_bank`)
        if clock is None and sources is not None:
            clock = sources.clock
        clock = clock if clock is not None else tempo.Clock()
        lfos = lfos if lfos is not None else lfo.LFOs(n=0)
        if not beside:                         # the meta controller's, declared by the first deck
            tempo.register(reg, clock)
        lfo.register(reg, lfos, clock)
        # the envelope bank (the five lane envelopes, plus extras) and
        # the step sequencer that fires them — registered beside the LFOs and
        # before attach, so "default" holds their knobs and an empty pattern
        envs = envelope.Envelopes()
        seq = sequencer.Sequencer()
        envelope.register(reg, envs, clock)
        sequencer.register(reg, seq, clock)
        # the hand rig's grip, a patch's own (each deck's; the on-air
        # deck's acts on the one world, `app._step_world`) — before attach, so
        # "default" holds it off
        grip.register(reg, grip.GripState())
        # the render window's placement registers before attach, so "default"
        # includes output.* and reset / the dirty dot see them
        if outputs is not None:
            made.outputs = outputs(reg)
        # one binding table for keys, pad, MIDI and lanes — read before
        # attach for the same reason: the desk's shared meta param, `desk.slew`,
        # is the table's
        bindings = table(reg)
        if attach:
            library.attach(reg)
            # a voice added later is fresh at its kind's defaults, not at the
            # values it was edited to before its group was first asked about
            library.fresh_from("lfo", lfos.fresh_values)
            library.fresh_from("env", envs.fresh_values)
            # …and a media channel at a new channel's
            library.fresh_from("channel", media_channels.fresh_values)
        if panel is not None:
            # the panel's own ui.* params, and its handles on what exists now
            made.panel = panel(reg, s, clock=clock, lfos=lfos, envs=envs, seq=seq,
                               output=made.outputs)
        # the router: this deck's evaluator over the sources every source
        # feeds — the meta controller's when handed in, else its own
        sources = sources if sources is not None else Sources()
        router = Router(reg, bindings, sources=sources)
        router.use_lfos(lfos, clock)           # they step inside the pass
        router.use_bank(envs, clock)           # …and so do the envelopes
        router.use_sequencer(seq, envs)        # after the banks begin, before the plan
        # the loadable patches (loadable.py): the library's `loadable/` files, landed on the
        # registry and the table; the project's bank loads through it
        loaded_patch = LoadedPatch(on_deck, reg, router)
        # its analyzer nodes run for this deck, from the first landing on
        loaded_patch.graph.analyzers = AnalyzerNodes(reg, router.lanes, audio)
        if renderer is not None:
            # a loadable patch's graph section sets the renderer's wiring and
            # hands it every hands node's state (`Renderer.ghost_states`)
            loaded_patch.graph.attach(renderer)
            # the bus cuts are the loaded patch's — the renderer
            # reads them off the loadable patches (`graph.bus_cuts_of`: `LoadedPatch.bus_cuts`)
            renderer.bus_source = loaded_patch
            renderer.deck_reg = reg            # whose picture it is (the poi's guide)
        # one Learn over the live table, whatever the MIDI gate says: a knob
        # or a hand completes it, the panel's prompt settles what the referee
        # refused (learn.py; the band.sel.* rule is the registry's `real`)
        learn = Learn(reg, router.table, lane=router.lane)   # hand:7 and hand:right.y: one axis
        if devices is not None:
            made.devices = devices(reg, router, learn, panel=made.panel,
                                   hand_settings=made.hands)
        # the project's startup loadable patch, once, now that everything it lands
        # on exists; a missing one is said on the panel and the app runs on.
        # A show that names none — a launch with no library, or one whose
        # startup patch is gone — lands the default patch instead
        # (`LoadedPatch.default`: a tesseract turning in the scene), so the
        # app never comes up on an empty frame
        if startup and not library.install.load_startup():
            loaded_patch.default()
        if warm:
            # every shape's faces, triangles and UVs built now, off the frame, the
            # startup loadable patch's shape first, so the first switch to a big one
            # (rectified 600-cell, 600-cell, 120-cell, Clifford torus) does not stutter
            geometry.warm_all(first=shape_of(s).form)
        # undo (undo.py), built after the startup loadable patch so a
        # launch starts with an empty stack: this deck's preset only, bases through the registry, table parts through the table, what
        # is loaded through the deck's marks, and a restore tells the router its
        # macros are acted on. The meta params are on `meta_stack`'s
        marks = Marks(loaded_patch.lib)
        undo_obj = undos.Undo(reg, router.table, marks=marks, only=in_patch,
                              on_restore=router.sync_macros,
                              # the dive's framing goes with the camera, and the
                              # dive is told how to take a restored camera
                              beside=DiveFrame(s),
                              # the LFOs' membership, read off the
                              # router at each step, so a re-classed router counts
                              banks=lambda: router._banks(),
                              # (the first deck is the one installed; the latch's words)
                              called=f"on deck {1 if install else 2}")
        reg.chase_undo = undo_obj          # one base chase hold, one step here
        if install:
            undos.install(undo_obj)        # what undo.push and the edit.* triggers reach
        return cls(reg=reg, view=s, table=router.table, router=router, lfos=lfos, envs=envs,
                   seq=seq, clock=clock, loaded_patch=loaded_patch, learn=learn, undo=undo_obj, marks=marks,
                   renderer=renderer, sources=sources, audio=audio)

    def chase(self, on: bool) -> bool:
        """Hold or let go of the base chase on this deck: the
        performer into this deck's bases, one step on this deck's undo.
        Returns whether it is on now. `deck.chase` is the same road."""
        return self.reg.base_chase(on, steps=self.undo)

    @classmethod
    def beside(cls, first: Deck, *, renderer=None, media=None, lfos=None) -> Deck:
        """A deck beside `first`: its own look — registry,
        view, table, router, banks, loadable patches, undo, `renderer` (on the same
        context; None headless) and `media` (its `Channels`, over the meta controller's
        sources) — over `first`'s shared meta params and rows, sources and clock.
        It attaches to nothing, loads nothing, installs nothing: the library,
        the strip and the undo keys stay `first`'s until `MetaController.point_panel`
        moves them. Nothing points at it yet."""
        deck = cls.build(
            library=first.loaded_patch.lib, control=None, audio=None,
            table=lambda reg: Bindings([], meta_table=first.table.meta_table),
            renderer=renderer, media=media, lfos=lfos,
            meta_reg=first.meta_reg, sources=first.sources,
            attach=False, startup=False, install=False, on_air=False)
        deck.audio = first.audio           # the one engine, which runs this deck's analyzers too
        deck.loaded_patch.graph.analyzers.audio = first.audio
        return deck

    def targets(self) -> list[tuple[Any, str, str]]:
        """The live objects a hot reload re-classes, as (object, module,
        class) — the deck itself, then the ones `app.main` lists for these
        objects, in its order; re-evaluated each swap, so a voice made since
        counts. The clock is listed here because the deck builds it."""
        r = self.renderer
        return [
            (self, "deck", "Deck"),
            *([(r, "render", "Renderer"),
               # the renderer's own pass and every scene's, each its targets
               *(x for sp in r._all_passes()
                 for x in ((sp, "render", "ScenePass"), (sp.target, "render", "SceneTarget"),
                           (sp.cover, "render", "CoverTarget"))),
               (r.fx, "fx", "FxChain"),
               (r.fx.state, "fx", "FxState"),
               # each shape's faces' picture and each pattern's, by node
               *(x for ft in (getattr(r, "face_pics", None), getattr(r, "pattern_pics", None))
                 if ft is not None
                 for x in ((ft, "render", "FaceTargets"),
                           *((t, "render", "FaceTarget") for t in ft.of.values())))]
             if r is not None else []),
            (self.view, "view", "ViewState"),
            # each node's state in the view's store, as it is at this swap
            # (its params are bound to it, so it is re-classed, never
            # replaced), by the module its class is of (a hands node's `ghost`)
            *[(st, type(st).__module__.rpartition(".")[2], type(st).__name__)
              for st in self.view.nodes.values()],
            # a camera's orbit, which writes its pose
            *[(st.orbit, "view", "Orbit") for st in self.view.nodes.values()
              if type(st).__name__ == "CameraState"],
            (self.reg, "params", "Registry"),
            # the meta controller's params this deck holds by reference
            *([(sr, "params", "MetaRegistry")]
              if (sr := getattr(self.reg, "meta_reg", None)) is not None else []),
            *[(p, "params", "Param") for p in self.reg],
            (self.marks, "library", "Marks"),
            (self.undo, "undo", "Undo"),
            # the router's shared half
            # (getattr: a stand-in deck has none)
            *([(src, "routing_sources", "Sources")]
              if (src := getattr(self, "sources", None)) is not None else []),
            (self.router, "routing", "Router"),
            (self.loaded_patch, "loadable", "LoadedPatch"),
            # its view of the library (getattr: a stand-in deck has none)
            *([(on, "library", "DeckLibrary"), (on.install, "library", "DeckInstall")]
              if (on := getattr(self.loaded_patch, "lib", None)) is not None else []),
            (self.loaded_patch.graph, "loadable", "GraphSection"),
            # its analyzer nodes (getattr: a stand-in deck has none)
            *([(an, "deck", "AnalyzerNodes")]
              if (an := getattr(self.loaded_patch.graph, "analyzers", None)) is not None
              else []),
            (self.learn, "learn", "Learn"),
            (self.clock, "tempo", "Clock"),
            (self.lfos, "lfo", "LFOs"),
            # the LFOs as they are at this swap: N of them, with gaps
            *[(lf, "lfo", "LFO") for lf in self.lfos.lfos],
            # the envelopes the same way (five lane ones and the
            # extras), and the sequencer with its lanes
            (self.envs, "envelope", "Envelopes"),
            *[(e, "envelope", "Envelope") for e in self.envs.voices],
            (self.seq, "sequencer", "Sequencer"),
            *[(ln, "sequencer", "Lane") for ln in self.seq.lanes],
            # the totem's state, once the panel hook registered it
            *([(st, "totem", "TotemState")]
              if (st := totem.state_of(self.reg)) is not None else []),
            # …and the poi's
            *([(sw, "poi", "PoiState")]
              if (sw := poi.state_of(self.reg)) is not None else []),
            # …and the grip's, each deck's own
            *([(gs, "grip", "GripState")]
              if (gs := getattr(self.reg, "grip", None)) is not None else []),
        ]


# ------------------------------------------------------------- the two decks

# the holders that are no device; a device's holder name is its role
KEYS = "window:keys"
MOUSE = "window:mouse"


class MetaRows:
    """The meta controller's table as `undo.Undo` reads a table: its rows, and none
    of what a deck's table has of its own (routes, desk layer, macros)."""

    bindings: tuple = ()
    macros: dict = {}  # noqa: RUF012 — never mutated: there are none

    def __init__(self, table):
        self.table = table

    @property
    def rows(self) -> list:
        return self.table.rows

    def set_rows(self, rows) -> None:
        self.table.set_rows(rows)

    def routes(self) -> tuple:
        return ()

    def desk(self) -> tuple:
        return ()

    def macros_doc(self) -> dict:
        return {}


@dataclass(frozen=True)
class MovedThen:
    """What a step of a player's move remembers of the moment it began.
    `gone`: the controllers not there then, so not "unplugged since". `decks`: each
    pointer's side, on air or off, as a side: the fader may have crossed by the undo."""

    gone: frozenset[str] = frozenset()
    decks: dict[str, Duty] = field(default_factory=dict)


class MetaPlayers:
    """Who holds what and who is where, as `undo.Undo` reads it (`Undo.moves`):
    one part of what the meta stack holds, restored through the meta controller."""

    heard: tuple[str, bool] | None = None    # what ⌘Z last said over the board, and if it warns

    def __init__(self, meta: MetaController):
        self.meta = meta

    def doc(self) -> dict:
        return self.meta.players.to_json()

    def then(self) -> MovedThen:
        return self.meta.moved_then()

    def put(self, doc: dict, then: MovedThen | None = None) -> None:
        self.meta.put_players(doc, then)

    def refuses(self, doc: dict, then: MovedThen | None = None) -> str | None:
        return self.meta.refuses_players(doc, then)

    def trouble(self) -> str:
        return self.meta.players.error


def meta_stack(first: Deck, moves: MetaPlayers | None = None) -> undos.Undo:
    """The meta controller's undo stack: an `Undo` over the
    `MetaRegistry` and the `MetaTable` every deck holds by reference, what
    is loaded through the library's `MetaMarks`, and with `moves` who holds what.
    `first` is whichever deck has the band hooks; the stack is no deck's. An
    environment device's own settings are its own stack's (`DeviceStacks`)."""
    return undos.Undo(first.meta_reg, MetaRows(first.meta_table), moves=moves,
                      called="on the meta controller",
                      marks=MetaMarks(first.loaded_patch.lib.base),
                      only=lambda p: p.group not in DEVICE_GROUPS)


# the param groups that are environment devices' own settings, each device on a
# stack of its own (`DeviceStacks`): an analyzer device's `band.<id>.*`
DEVICE_GROUPS = ("analyzer",)


class NoRows:
    """A table with nothing in it, as `undo.Undo` reads one: a device's stack
    watches params alone."""

    bindings: tuple = ()
    macros: dict = {}  # noqa: RUF012 — never mutated: there are none

    def routes(self) -> tuple:
        return ()

    def desk(self) -> tuple:
        return ()

    def macros_doc(self) -> dict:
        return {}


class LayoutMarks:
    """What is loaded, for an analyzer device's stack: its band layout
    (`band.<id>.layout`), put back first so its bands exist before their values,
    and the band patch it is on (`control.Control.current`, what it landed),
    put back last."""

    def __init__(self, reg, role: str, control=None):
        self.reg, self.role, self.pid, self.control = reg, role, f"band.{role}.layout", control

    def take(self):
        p = self.reg.get(self.pid)
        c = self.control
        on = (None, None) if c is None else (
            c.current.get(self.role), copy.deepcopy(c._landed.get(self.role)))
        return (None if p is None else p.base, *on)

    def before(self, mark) -> None:
        p = self.reg.get(self.pid)
        if p is not None and mark is not None and mark[0] is not None and p.base != mark[0]:
            p.set(mark[0])

    def put(self, mark) -> None:
        c = self.control
        if c is None or mark is None:
            return
        _layout, name, landed = mark
        for table, v in ((c.current, name), (c._landed, landed)):
            if v is None:
                table.pop(self.role, None)
            else:
                table[self.role] = copy.deepcopy(v)


class DeviceStacks:
    """An undo stack for each environment device with settings of its own — each
    analyzer device the engine lists (`AudioEngine.listed`), over its
    `band.<id>.*` params on the `MetaRegistry`, its layout as what is loaded —
    kept in step with the list and ticked with the other stacks, each installed
    for ⌘Z by its role (`undo.install_device`)."""

    def __init__(self, reg, audio=None, control=None):
        self.reg, self.audio, self.control = reg, audio, control
        self.stacks: dict[str, undos.Undo] = {}

    def _sync(self) -> None:
        listed = getattr(self.audio, "listed", None)
        have = {lst.id: lst for lst in listed()} if listed is not None else {}
        for role in [r for r in self.stacks if r not in have]:
            del self.stacks[role]
            undos.install_device(role, None)
        for role, lst in have.items():
            if role not in self.stacks:
                pre = f"band.{role}."
                u = undos.Undo(self.reg, NoRows(), tagged=(), watches_reg=False,
                               marks=LayoutMarks(self.reg, role,
                                                 getattr(self, "control", None)),
                               called=f"on analyzer {lst.label}",
                               only=lambda p, pre=pre: p.id.startswith(pre))
                self.stacks[role] = u
                undos.install_device(role, u)

    def tick(self, now: float) -> None:
        self._sync()
        for u in list(self.stacks.values()):
            u.tick(now)


def _carry(src: Deck, dst: Deck) -> None:
    """What `LoadedPatch.document` does not hold and a copy must: the turn as it stands (`pose` folds
    it, which is not the same bits), each instancing node's and the media path's phases, each
    param's running state with its chase ledger (`Registry.take_running`: the pose's
    ledger too, which no snapshot holds), each row's and bank's, and the renderer's
    clocks. One clock steps both
    banks, so nothing here is a lock: each deck runs on from where the copy left it.
    A clip's place and the trails are not carried: a load's start empty."""
    dst.router.modgraph                  # noqa: B018 — its lost rows forgotten first
    sv, dv = src.view, dst.view
    for name, c in dv.nodes.items():
        got = sv.nodes.get(name)
        if isinstance(c, ShapeState) and isinstance(got, ShapeState):
            c.take_spin(got)
        elif isinstance(c, InstancesState) and isinstance(got, InstancesState):
            c.phase = got.phase               # an instancing node's motion
        elif isinstance(c, PatternState) and isinstance(got, PatternState):
            c.media_phase = got.media_phase   # the pattern's media path
    dst.reg.take_running(src.reg)
    dst.router.take_running(src.router)
    theirs = src.router._banks()
    for scheme, bank in dst.router._banks().items():
        _carry_bank(theirs[scheme], bank)
    dst.seq.__dict__.update({k: copy.copy(v) for k, v in src.seq.__dict__.items()
                             if k in SEQ_RUNNING})
    if src.renderer is not None and dst.renderer is not None:
        dst.renderer.take_running(src.renderer)


# the sequencer's runtime, what `sequencer.Sequencer` keeps on the class until it runs
SEQ_RUNNING = frozenset(("k_last", "epoch_seen", "playhead", "pulses", "shift", "pending",
                         "last_spb", "was_running", "stopped"))


def _carry_bank(src, dst) -> None:
    """One modulator bank's running state: each voice's fields marked runtime (not
    in its `repr`), the frame's outputs and a random LFO's stream."""
    for n, voice in src._voices.items():
        mine = dst._voices.get(n)
        if mine is None:
            continue
        for f in fields(voice):
            if not f.repr:
                setattr(mine, f.name, copy.deepcopy(getattr(voice, f.name)))
    dst.outputs = list(src.outputs)
    dst.pending = getattr(src, "pending", False)
    rng = getattr(src, "rng", None)
    if rng is not None:
        dst.rng.setstate(rng.getstate())


class MetaController:
    """What is set for a performance or an install, around the looks: it owns
    exactly two `Deck`s (`docs/GLOSSARY.md`) and says which deck each holder is
    on. Each controller has its own pointer (`pointer(role)`, `point`), and so do
    the keys and the mouse, and the panel has its own (`panel_pointer`,
    `point_panel`): none moves with another, so players can sit on either deck
    and the panel can show either. `on_air_pointer` is the deck the outputs
    show; it stays on deck 1 until the crossfader decides it.

    A holder reads through its pointer each time. `point` moves only the
    pointer: what a holder kept of the deck it left is its own to let go when
    it next looks (`MidiIO._follow_pointer`). A deck not in `decks` is refused.

    `undo` is its own stack (`meta_stack`), beside one on each deck:
    `stacks` are the three, all ticked each frame. A stack stays with its `Deck`
    whatever points at it. A player's move is one step on `undo`, and
    its undo goes the same road back (`put_players`).

    `players` say where the controllers go: a controller's pointer
    starts on the deck its player's duty says (`deck_for`), `move_player` moves
    all a player holds, `register` moves a controller to a player. On air is
    `on_air`, off air `off_air`; when the crossfader moves `on_air_pointer`
    (`follow_fader`) both duties go across. The keys and the mouse are no player's
    and act on the picture, so they go across too; the panel stays where it was
    put. `on_players` is told when who holds what changes: a pad's rows name its
    player, so the device list reads it again.

    `mix` is the crossfader (`output.xfade`, `output.xfade_s`): `tick` runs a
    timed `crossfade` and follows the fader, and `parked` is the one list of decks
    off air, what `Host.off_air` reads. `row_load` is where a bank verb from a row
    lands (each deck's `DeckInstall` asks it), and `bars_load` why it may not now."""

    # (class-level: read by a meta controller from before a hot reload)
    timed: TimedFade | None = None
    playing: Any = None               # the playlist being played (`playlist.Playing`)
    # role → where it is (`DeviceRegistry.presence`, app.main); None: always there
    presence: Callable[[str], str] | None = None
    relist = False                    # an undo changed who holds what: `tick` tells `on_players`

    def __init__(self, first: Deck, second: Deck, players: Players | None = None,
                 mix: Mix | None = None):
        self.decks = (first, second)
        for deck in self.decks:
            project = getattr(getattr(getattr(deck, "loaded_patch", None), "lib", None), "install", None)
            if isinstance(project, DeckInstall):     # (a stand-in deck has none)
                project.meta = self
        reg = getattr(first, "reg", None)
        fader = reg.get("output.xfade") if reg is not None else None
        if fader is not None:         # (a lambda: a bound method would outlast a hot reload)
            fader.touched = lambda u: self.fader_touched(u)
        self.mix = mix if mix is not None else Mix()
        self.parked = [second]
        self.on_air_moved: list[Callable[[Deck], Any]] = []   # told after on air moves
        self.players = players if players is not None else Players()
        self.on_players: list[Callable[[], Any]] = []
        self.seats: dict[str, int] = {}     # role → the player it was last placed for
        self.on_air_pointer = Pointer(first)
        self.panel_pointer = Pointer(first)
        self.pointers: dict[str, Pointer] = {}
        self.on_panel: list[Callable[[Deck], Any]] = []   # told after the panel moves
        self.undo = meta_stack(first, MetaPlayers(self))
        self.device_undo = DeviceStacks(getattr(first, "meta_reg", None))   # its engine: `app.main`
        undos.install_meta(self.undo)
        undos.on_air(first.undo)
        # the analyzer the desk controls is the on-air deck's (`AudioEngine.controls`)
        audio = getattr(first, "audio", None)
        if audio is not None and hasattr(audio, "on_air_moved"):
            audio.on_air = lambda: self.on_air.analyzer_owner
            self.on_air_moved.append(lambda _deck: audio.on_air_moved())

    @property
    def on_air(self) -> Deck:
        return self.on_air_pointer.deck

    @property
    def off_air(self) -> Deck:
        return self.decks[1] if self.on_air is self.decks[0] else self.decks[0]

    @property
    def panel(self) -> Deck:
        return self.panel_pointer.deck

    def words(self, deck: Deck) -> str:
        """`deck` as the panel says it: "deck 1 · on air", "deck 2 · off air"."""
        return f"{self.deck_name(deck)} · {'on air' if deck is self.on_air else 'off air'}"

    @property
    def mixing(self) -> bool:
        """Is the deck off air in the picture, or about to be: the fader between its
        ends, or a timed fade asked for, even while it is still within `ENDS`?"""
        return self.timed is not None or between_ends(self.mix.xfade)

    def bars_load(self) -> str | None:
        """Why a bank verb from a row may not load now, or None when it may: changing
        what is on air is intentional, never from the desk. While
        the crossfader is between its ends both decks are on air. The panel's own load
        is the intentional one and never asks."""
        if self.mixing:
            return ("not loaded: the crossfader is between its ends or fading, so both decks "
                    "are on air. Let it reach one end first")
        return None

    def off_air_project(self) -> DeckInstall | None:
        """The deck off air's bank view (a stand-in deck has none)."""
        project = getattr(getattr(getattr(self.off_air, "loaded_patch", None), "lib", None), "install", None)
        return project if isinstance(project, DeckInstall) else None

    def row_load(self) -> tuple[DeckInstall | None, str | None]:
        """Where a bank verb from a row lands, and why it may not: (where, None) or
        (None, why). A press always loads into the deck
        off air, whichever deck its player or the keys are on, and never touches the room.
        A load is the meta controller's verb, the named exception to "a row acts only on
        the `Deck` its player is on"; no loadable patch's row can reach it (`routing.meta_refusal`)."""
        why = self.bars_load()
        return (None, why) if why is not None else (self.off_air_project(), None)

    def loaded_words(self, name: str) -> str:
        """The status line after a row's load: what, where, and that the room is as it
        was. ⌘Z only where it is true (`undo.takes_back`): coming to the deck later
        latches it."""
        off = self.deck_name(self.off_air)
        back = "; ⌘Z takes it back" if undos.takes_back(self.off_air.undo) else ""
        return f"{name} loaded off air on {off}; the room still sees {self.deck_name(self.on_air)}{back}"

    def deck_name(self, deck: Deck) -> str:
        return f"deck {deck_number(self.decks, deck)}"

    def bars_copy(self) -> str | None:
        """Why "copy on air to off air" may not run now, or None. Between the fader's
        ends, or in a timed fade, the deck off air is in the picture: a copy would jump
        every output."""
        if self.mixing:
            return ("not copied: the deck off air is in the picture while the crossfader is "
                    "between its ends or fading. Let it reach one end first")
        return None

    @property
    def stacks(self) -> tuple[undos.Undo, ...]:
        """Every deck's undo stack and this one's; the devices' are `device_undo`'s."""
        return (self.decks[0].undo, self.decks[1].undo, self.undo)

    def pointer(self, holder: str) -> Pointer:
        """`holder`'s pointer, on deck 1 the first time it is asked for, and
        kept by name, so a controller unplugged and back is where it was."""
        got = self.pointers.get(holder)
        if got is None:
            if holder in (KEYS, MOUSE):
                deck = self.on_air
            else:
                player = self.players.player_of(holder)
                deck, self.seats[holder] = self.deck_for(player.duty), player.number
            got = self.pointers[holder] = Pointer(deck)
        return got

    def deck_for(self, duty: Duty | str) -> Deck:
        """The `Deck` a duty means now."""
        return self.on_air if Duty(duty) == Duty.ON_AIR else self.off_air

    def deck_of_player(self, number: int) -> Deck:
        return self.deck_for(self.players.get(number).duty)

    def move_player(self, number: int, duty: Duty | str) -> None:
        """Player `number` to `duty`, remembered, and everything it holds with
        it. It stays until someone moves it. Each controller lets go of the deck
        it left at its next `act` (`Router.pad_left`, `MidiIO._follow_pointer`,
        `routing.let_go_lost`); a row on it there goes dormant in that deck's
        next pass. One step on the meta stack."""
        duty = Duty(duty)
        if self.players.get(number).duty != duty:
            undos.push_meta(f"player {number} to {duty.value.replace('_', ' ')}")
        self.players.move(number, duty)
        self._place(number)

    def _place(self, number: int) -> None:
        deck = self.deck_of_player(number)
        for role, p in self.pointers.items():
            if role not in (KEYS, MOUSE) and self.players.player_of(role).number == number:
                p.deck, self.seats[role] = deck, number

    def reseat(self) -> None:
        """A controller whose player changed by a change of the device list (the
        first pad disabled, so the next is player 1's) goes to that player's deck.
        One whose player is the same stays where it is, mapped elsewhere or not."""
        for role, p in self.pointers.items():
            if role not in (KEYS, MOUSE):
                number = self.players.player_of(role).number
                if self.seats.get(role) != number:
                    p.deck, self.seats[role] = self.deck_of_player(number), number

    def place_players(self) -> None:
        """Every player where its duty says: for what moves on air, so an
        on-air player stays on air and an off-air one with the off-air `Deck`."""
        for player in self.players:
            self._place(player.number)

    def register(self, role: str, number: int) -> None:
        """Player `number` holds the controller `role` from now on, remembered;
        the controller goes to that player's deck. One step on the meta stack."""
        self.players.get(number)
        if self.players.player_of(role).number != number:     # (holds already: nothing to write)
            undos.push_meta(f"{role} to player {number}")
            self.players.hold(role, number)
        self.point(role, self.deck_of_player(number))
        self.seats[role] = number
        for fn in self.on_players:
            fn()

    def rename_controller(self, old: str, new: str) -> None:
        """The controller `old` is called `new`, as the other Mac took the name first:
        its holder, its seat and its pointer go with it. `old`, now that Mac's controller,
        starts where any new one does."""
        self.players.rename(old, new)
        if old in self.seats:
            self.seats[new] = self.seats.pop(old)
        if old in self.pointers:
            pointer = self.pointers.pop(old)
            if new in self.pointers:        # (it opened under its new name first: that one stays)
                self.pointers[new].deck = pointer.deck
            else:
                self.pointers[new] = pointer

    def _where_is(self, role: str) -> str:
        return self.presence(role) if self.presence is not None else THERE

    def moved_then(self) -> MovedThen:
        """What a step about to begin must remember (`MovedThen`)."""
        players = self.players
        roles = dict.fromkeys((*players.known, *players.held, *self.pointers))
        roles = [r for r in roles if r not in (KEYS, MOUSE)]
        return MovedThen(frozenset(r for r in roles if self._where_is(r) != THERE),
                         {r: Duty.ON_AIR if p.deck is self.on_air else Duty.OFF_AIR
                          for r, p in self.pointers.items() if r not in (KEYS, MOUSE)})

    def refuses_players(self, doc: dict, then: MovedThen | None = None) -> str | None:
        """Why who holds what may not go back to `doc` now: a controller it moves
        that was there when the step began and is unplugged now. Going back would reopen it
        under another name, a device nobody has. One off the device list passes: nothing
        opens for a role no entry lists, there is no plugging it back in to ask for, and
        nothing must wait behind it for good. One already gone then goes back as it came,
        and a duty moves no holder."""
        was, now = doc["controllers"], self.players.held
        gone = then.gone if then is not None else frozenset()
        unplugged = [r for r in sorted({*was, *now})
                     if was.get(r) != now.get(r) and r not in gone
                     and self._where_is(r) == UNPLUGGED]
        if not unplugged:
            return None
        it = "it" if len(unplugged) == 1 else "them"
        return f"{', '.join(unplugged)} unplugged since that move. Plug {it} back in and try again"

    def put_players(self, doc: dict, then: MovedThen | None = None) -> None:
        """An undo of a move: who holds what and who is where as `doc` says,
        remembered. A controller the step moved, by its holder or its player's duty, goes
        back to the side it was on as the step began, so one mapped off air stays off the
        room's deck, or where its player's duty says if it had no pointer then. One nobody
        moved stays, mapped since or not. (Not `reseat`, which knows only the duty's deck.)
        The device list is read again from `tick`, never here: the ⌘Z may be a row
        firing inside a device's own `act`, and that list closes and opens devices."""
        players = self.players
        was = {r: (players.player_of(r).number, players.player_of(r).duty)
               for r in self.pointers if r not in (KEYS, MOUSE)}
        held = dict(players.held)
        players.put(doc)
        sides = then.decks if then is not None else {}
        for role, seat in was.items():
            player = players.player_of(role)
            if (player.number, player.duty) != seat:
                self.pointers[role].deck = self.deck_for(sides.get(role, player.duty))
                self.seats[role] = player.number
        if players.held != held:
            self.relist = True

    def _ours(self, deck: Deck) -> Deck:
        if not any(deck is d for d in self.decks):
            raise ValueError("MetaController: that deck is not one of its two")
        return deck

    def point(self, holder: str, deck: Deck) -> None:
        """Move one holder to `deck`; nothing else moves."""
        self.pointer(holder).deck = self._ours(deck)

    def point_panel(self, deck: Deck) -> None:
        """Move the panel to `deck`, and with it what follows the panel: the
        library's verbs (`Library.pointer` is this pointer), Learn, and the undo
        that `undo.push` and the `edit.*` triggers reach. Nothing else moves."""
        self.panel_pointer.deck = self._ours(deck)
        undos.install(deck.undo)
        for fn in self.on_panel:
            fn(deck)

    # ---- the crossfader: on air by the fader's side, no swap ----

    def follow_fader(self) -> bool:
        """On air follows the side the fader is on, past `MIDDLE` so a fader
        sitting at the middle never flaps. True when on air moved."""
        x, first, second = self.mix.xfade, *self.decks
        if self.on_air is first and x >= 0.5 + MIDDLE:
            self._go_on_air(second)
        elif self.on_air is second and x <= 0.5 - MIDDLE:
            self._go_on_air(first)
        else:
            return False
        return True

    def _go_on_air(self, deck: Deck) -> None:
        """`deck` on air: the meta controller's lead with it, what the deck left held of a
        chase let go there (one step on its stack), every player where its duty now
        says, the keys and the mouse with the picture they act on. A press across
        the move ends on the deck it was made on, as any move's does
        (`routing.let_go_lost`). The panel and the undo it reaches stay, though that
        stack latches: what ⌘Z would take back has gone on or off air (`undo.on_air`)."""
        left = self.on_air
        left.chase(False)
        self.on_air_pointer.deck = deck
        undos.on_air(deck.undo)
        self.parked[0] = left
        meta_reg = deck.meta_reg
        if meta_reg is not None:
            meta_reg.on_air_reg = deck.reg
        self.place_players()
        for holder in (KEYS, MOUSE):
            p = self.pointers.get(holder)
            if p is not None:
                p.deck = deck
        for fn in self.on_air_moved:
            fn(deck)

    def crossfade(self, to: float | None = None, seconds: float | None = None) -> None:
        """Run the fader to `to` (None: the end of the deck off air) over `seconds`,
        by default `output.xfade_s`, read now; 0 is a cut. `tick` moves it, from the
        fader's place. A hand on the fader meanwhile ends it there. Asked again while
        one runs, with no `to`, it does nothing: past the middle on air has crossed, so
        "the deck off air" is where it came from, and a double click would turn back."""
        if to is None:
            if self.timed is not None:
                return
            to = 1.0 if self.on_air is self.decks[0] else 0.0
        self.timed = TimedFade(self.mix.xfade, float(to),
                               self.mix.seconds if seconds is None else float(seconds))

    def fader_touched(self, u: float) -> bool:
        """The desk's fader at `u`, caught or not. A timed fade leaves it behind, so
        soft pickup would ignore a hand until it crossed the moving value: moved
        `HAND_MOVE` from where its first message said, the fade ends where it is, and
        pickup then catches the fader there. A pot at rest jitters less than that, and
        such a message is dropped (True): written, even caught, or caught as the fade
        passes it, it would end the fade (`tick`) with the fader stranded at the pot."""
        run = self.timed
        if run is None:
            return False
        if run.hand is None:
            run.hand = u
        elif abs(u - run.hand) >= HAND_MOVE:
            self.timed = None
            return False
        return True

    def tick(self, now: float, dt: float) -> None:
        """Once a frame: an undo's change of who holds what told, a timed fade's step,
        through `output.xfade`'s `Param`, then on air by the fader, then the playlist,
        which sees the frame's deck on air. `dt` dates a fade asked for since the last
        frame."""
        if self.relist:
            self.relist = False
            for fn in self.on_players:
                fn()
        run = self.timed
        if run is not None:
            if self.mix.xfade != run.wrote:
                self.timed = None             # a hand took the fader
            else:
                if run.began is None:
                    run.began = now - dt
                done = now - run.began >= run.seconds
                x = run.to if done else (run.start + (run.to - run.start)
                                         * (now - run.began) / run.seconds)
                self._write_fader(x)
                run.wrote = self.mix.xfade
                if done:
                    self.timed = None
        self.follow_fader()
        if self.playing is not None:
            self.playing.tick(now)

    def _write_fader(self, x: float) -> None:
        p = self.decks[0].reg.get("output.xfade")
        if p is not None:
            p.set(x)
        else:
            self.mix.xfade = x                # (no param: a test rig with no outputs hook)

    # ---- copy on air to off air: the second verb ----

    def copy_on_air(self) -> list[str]:
        """The deck on air's look onto the deck off air, so the two run as one
        until someone touches either. One step on the off-air deck's stack; onto an
        empty deck, none, since there is nothing to go back to. What it does to the
        deck on air: nothing. Returns the ids the document names that the deck
        lacks. See `_carry` for what a document does not hold."""
        src, dst = self.on_air, self.off_air
        name, loaded_patch = src.loaded_patch.current, dst.loaded_patch
        empty = loaded_patch.current is None and dst.graph.spec is None and not dst.undo.stack
        doc = src.loaded_patch.document(name or "untitled")
        undos.push_on(dst.reg, f"copy {name or 'untitled'} from on air", load=True)
        missing = loaded_patch.load_doc(doc)
        _carry(src, dst)
        loaded_patch.landing = (*copy.deepcopy(src.loaded_patch.landing[:2]), None)
        loaded_patch._landed(name)
        loaded_patch.unsaved = src.loaded_patch.unsaved
        if empty:
            dst.undo.clear()
        return missing

    def targets(self) -> list[tuple[Any, str, str]]:
        """The live objects a hot reload re-classes (the decks list their own)."""
        return [(self, "deck", "MetaController"),
                (self.players, "players", "Players"),
                *[(p, "players", "Player") for p in self.players],
                (self.undo, "undo", "Undo"),
                (self.undo.marks, "library", "MetaMarks"),
                (self.undo.table, "deck", "MetaRows"),
                *([(self.undo.moves, "deck", "MetaPlayers")] if self.undo.moves is not None else []),
                *([(self.playing, "playlist", "Playing")] if self.playing is not None else []),
                (self.on_air_pointer, "pointer", "Pointer"),
                (self.panel_pointer, "pointer", "Pointer"),
                *[(p, "pointer", "Pointer") for p in self.pointers.values()]]


# ------------------------------------------------------------- the fade

@dataclass
class Mix:
    """What `output.xfade` and `output.xfade_s` write: the crossfader, 0 deck 1
    alone and 1 deck 2 alone, and the seconds a timed fade runs it over
    (`MetaController.crossfade`)."""

    xfade: float = 0.0
    seconds: float = 2.0


@dataclass
class TimedFade:
    """A timed fade running: from `start` to `to` over `seconds`. `began` is set at
    its first `tick`; `wrote` is where it left the fader, so a hand on it shows."""

    start: float
    to: float
    seconds: float
    began: float | None = None
    wrote: float = 0.0
    hand: float | None = None         # the desk's fader as its first message said

    def __post_init__(self):
        self.wrote = self.start


# How far past the middle the fader must go before on air moves, each way: 4 steps
# of a 7-bit desk fader (1/127), more than one at rest jitters by, and small
# enough that "closer to" is what it reads as
MIDDLE = 0.03
# How near an end counts as that end: 2 steps of a 7-bit desk fader, so a worn fader
# resting at CC 1 is at its end, mixes nothing and bars nothing
ENDS = 2 / 127
# How far a desk fader must move to take a timed fade from itself: above its jitter
HAND_MOVE = 2.5 / 127     # (so 3 steps, whatever the floats)


def between_ends(x: float) -> bool:
    """Is the crossfader away from both ends, so both decks are in the picture?"""
    return ENDS < x < 1.0 - ENDS


XFADE_TIP = ("The crossfader, as a DJ mixer's: 0 deck 1 alone, 1 deck 2 alone, and what is "
             "on air is the deck it is closer to. The desk's crossfader. Fading into an "
             "empty deck is black. Never saved.")
XFADE_S_TIP = "How long a timed fade runs the crossfader, in seconds. 0 is a cut. Never saved."


def register_xfade(reg, mix: Mix) -> list[str]:
    """`output.xfade` and `output.xfade_s`: the meta controller's,
    like `output.dim` — group `output`, never persisted, not modulatable (a band
    on the fade would cut the room on every kick) — so they cross no file. The
    desk's crossfader is the first (`apc40.META_CONTROLS`)."""
    settings = {"group": "output", "persist": False}
    reg.continuous("output.xfade", "Crossfade", lambda: mix.xfade,
                   lambda v: setattr(mix, "xfade", min(1.0, max(0.0, float(v)))),
                   lo=0.0, hi=1.0, tip=XFADE_TIP, **settings)
    reg.continuous("output.xfade_s", "Fade seconds", lambda: mix.seconds,
                   lambda v: setattr(mix, "seconds", min(30.0, max(0.0, float(v)))),
                   lo=0.0, hi=30.0, tip=XFADE_S_TIP, **settings)
    return ["output.xfade", "output.xfade_s"]


def draw_size(full: tuple[int, int], cap: tuple[int, int] | None, fading: bool) -> tuple[int, int]:
    """The size a deck off air draws an output of size `full` at:
    the output's own during a fade (its frame then fits the render cap as the
    on-air deck's does), `preview_size` (under the cap, at most 1280 px on its
    long side) otherwise, what the panel's backdrop draws (`Fade.preview`)."""
    return (int(full[0]), int(full[1])) if fading else preview_size(full, cap)


def hand_over(main, off_air) -> None:
    """What the off-air deck's renderer reads this frame that the frame gave the
    on-air one: the bands, the window's ground, its cut-through and the render cap (on both
    renderers). Its dim stays 1: the mix is laid before the on-air deck's dim. Its
    look — wiring, media, bus cuts, extra hands — is its own, and the meta controller's wires
    (the clouds, the hands' source, the poi) stand on both from `app.main`, so
    either deck can be on air."""
    off_air.bands = getattr(main, "bands", ())
    off_air.bg_alpha = getattr(main, "bg_alpha", 1.0)
    off_air.cut_through = getattr(main, "cut_through", True)
    off_air.max_frame = getattr(main, "max_frame", None)
    off_air.dim = 1.0


# the fade at which a deck with a dream takes the worker, and how long after a
# fade the deck off air keeps its frame-sized targets (frames, 2 s at 60 Hz)
LEND_AT = 0.05
REST_FRAMES = 120
# what a warm draw draws at: small, since a compile does not depend on the size
WARM_SIZE = (64, 36)


def _spec_of(deck):
    """The graph `deck` has landed; a stand-in with none: None."""
    return getattr(getattr(deck, "graph", None), "spec", None)


def dreams(deck) -> bool:
    """Does this deck's look use the dream worker now: a dream (the
    effect file `dream`, any instance) in its graph, turned on?"""
    spec = deck.graph.spec
    if spec is None:
        return False
    names = {e.name for e in spec.effects if e.file == "dream"}
    for w in spec.wires or ():
        names |= {effect_of(x) for x in (w.src, w.node) if x.partition(".")[0] == "dream"
                  and wire_node_kind(x) in ("effect", "slot")}
    values = deck.renderer.fx.state.values
    return any(bool(values.get(n, {}).get("on")) for n in names)


class Fade:
    """The one mix between the deck on air and the other. `k` is the
    other's share of the picture, off `output.xfade`. Once a frame before the on-air
    deck draws: `begin_frame` (the dream worker's lend, and at 0 the fade's rest);
    above 0, the deck off air draws (`draw`) and each view carries its picture for
    `Renderer._compose` to mix. `targets` are its frame textures, one per output,
    let go `REST_FRAMES` after the fade with that deck's other frame-sized targets.
    Which deck is which reads through `pointer`, the meta controller's on air."""

    def __init__(self, on_air: Deck, off_air: Deck, mix: Mix, ctx=None, *, dream=None,
                 make_target: Callable[[Any], Any] = Offscreen, pointer: Pointer | None = None):
        self.decks = (on_air, off_air)
        self.pointer = pointer if pointer is not None else Pointer(on_air)
        self.mix, self.ctx = mix, ctx
        self.dream = dream
        self.make_target = make_target
        self.targets: list = []
        self.lent_to = self.rest = self.on_air  # who has the worker; the deck the fade left
        self.error = ""
        self.drew = False                  # did the deck off air's fade draw the last frame?
        self.previewed = False             # …or the panel's backdrop? (`preview`)
        self.first_ok = False              # did a fade's draw of the first view hold?
        self.shown = None                  # the `Preview` handed a fade's texture
        self.resting = REST_FRAMES         # frames at 0 since it last did
        self.warm_deck: Deck | None = None   # the deck to draw once (`ask_warm`)
        self.warm_error = ""               # what its last warm draw said, until the next
        self.said: Callable[[str], Any] | None = None   # told when a warm draw fails
        # each deck's graph as last told (`ask_warm`): a save lands no new one
        self.specs = {id(d): _spec_of(d) for d in self.decks}

    @property
    def on_air(self) -> Deck:
        return self.pointer.deck

    @property
    def off_air(self) -> Deck:
        return self.decks[1] if self.on_air is self.decks[0] else self.decks[0]

    @property
    def k(self) -> float:
        """The deck off air's share of the picture: 0 at the on-air deck's end of
        the fader, so that deck draws alone, by the bytes it draws alone. Within
        `ENDS` of an end the fader is at that end."""
        x = self.mix.xfade
        if not between_ends(x):
            x = 0.0 if x < 0.5 else 1.0
        return x if self.on_air is self.decks[0] else 1.0 - x

    def begin_frame(self) -> None:
        """The frame's start, whatever `k`: the lend; and at 0 what the fade
        said is forgotten, and after `REST_FRAMES` its frame-sized targets are
        let go (the render context is current)."""
        self.previewed = False
        self.lend()
        if self.k > 0.0:
            self.resting = 0
            return
        self.drew, self.error = False, ""
        if self.resting < REST_FRAMES:
            self.resting += 1
            if self.resting == REST_FRAMES:
                self.close()
                self.off_air.renderer.release_sized()

    def lend(self) -> None:
        """One dream worker: at rest the on-air deck's, and in a fade
        the deck coming in's while its look has a dream on (`dreams`) — from
        `LEND_AT` on and until the fader reaches an end, so a fader nudged or
        jittering at the bottom of its throw never wipes the on-air deck's dream,
        and on air moving at the middle, where neither deck stops being drawn,
        restarts nothing. The deck that gave it up holds its last dream. One
        comparison a frame until the answer moves."""
        k = self.k
        if k <= 0.0:
            self.rest = self.on_air
        rest = self.rest
        coming = self.decks[1] if rest is self.decks[0] else self.decks[0]
        share = k if coming is self.off_air else 1.0 - k
        take = k > 0.0 and dreams(coming) and (self.lent_to is coming or share >= LEND_AT)
        to = coming if take else rest
        if to is self.lent_to:
            return
        self.lent_to = to
        if self.dream is None:
            return
        for d in self.decks:
            d.renderer.fx.dream_source = self.dream if d is to else None
        self.dream.lend(to.reg)

    def ask_warm(self, deck: Deck) -> None:
        """A preset listener: a look landed on `deck`, or was saved, which landed no
        new graph and must not wipe a trail, so only a new graph counts. If `deck` is
        off air, draw it once at the next frame (`warm`), which is on the render
        context, as a copy or a load from the panel is not. A deck on air is drawn."""
        spec = _spec_of(deck)
        if spec is self.specs.get(id(deck)):
            return
        self.specs[id(deck)] = spec
        if deck is self.off_air:
            self.warm_deck = deck

    def warm(self, w: int, h: int, dpr: float, switches, samples: int | None = None) -> bool:
        """Once after a copy or a load: the deck off air drawn small and thrown
        away, so a shader's compile lands now and not in a fade's first frame.
        Not above 0, where it is drawn anyway, nor once that deck
        has gone on air. Leaves nothing: its delays hold nothing again, its targets
        go. A raise stays on `warm_error` until the next warm draw, and `said` is
        told at once: this is the moment to learn it. True when it drew."""
        deck, self.warm_deck = self.warm_deck, None
        if deck is None or deck is not self.off_air or self.k > 0.0:
            return False
        r = deck.renderer
        tgt = self.make_target(self.ctx)
        why = ""
        try:
            hand_over(self.on_air.renderer, r)
            view = OutputDraw(replace(switches, dim=1.0), WARM_SIZE, target=tgt.fit(WARM_SIZE),
                        viewport=(0, 0, *WARM_SIZE), samples=samples)
            r.draw_outputs(deck.view, w, h, dpr, [view])
            why = view.error or ""
        except Exception as e:  # noqa: BLE001 — the deck off air must not cost the on-air deck
            why = f"{type(e).__name__}: {e}"[:160]
        finally:
            tgt.release()
            r.reset_delays()
            r.release_sized()
        self.warm_error = f"warm draw: {why}" if why else ""
        if why and self.said is not None:
            self.said(f"the deck off air will not draw: {why}")
        return not why

    def preview(self, panel_view, w: int, h: int, dpr: float, full: tuple[int, int],
                switches) -> bool:
        """The deck off air for the panel's backdrop (`panel_view`, an
        `outputs.Preview`), after `draw`: a fade's own picture on a frame the deck
        already drew, since its delays turn once a frame (`render.py`), else one
        draw at `draw_size(full, cap, False)` into the preview's tap — and the
        picture the deck wires into `canvas.image`, when it wires one, in
        place of the tap's. A raise is said on `error`, and a frame that fails leaves the last picture lit. True when
        it published."""
        self.previewed = True
        if self.drew and self.targets:
            if not self.first_ok:
                return False
            panel_view.own = False
            panel_view.publish(self.targets[0].tex, 0.0)
            self.shown = panel_view         # (a texture of ours: `_forget_shown`)
            return True
        self.shown = None
        tap = panel_view.tap
        if tap is None:
            return False
        r = self.off_air.renderer
        self.resting = 0                   # its frame-sized targets rest as a fade's do
        # a picture the deck wires into `canvas.image` is its backdrop
        wired = getattr(r, "canvas_wired", None)
        own = wired is not None and wired()
        try:
            hand_over(self.on_air.renderer, r)
            size = draw_size(full, r.max_frame, False)
            view = OutputDraw(replace(switches, dim=1.0), size, target=tap.fit(size),
                        viewport=(0, 0, *size))
            r.canvas_wanted = own
            r.draw_outputs(self.off_air.view, w, h, dpr, [view])
        except Exception as e:  # noqa: BLE001 — the deck off air must not cost the on-air deck
            self.error = f"{type(e).__name__}: {e}"[:160]
            return False
        finally:
            r.canvas_wanted = False
        if view.error:
            self.error = view.error
            return False
        panel_view.own = own
        panel_view.publish(r.canvas_tex if own else tap.tex, 0.0)
        return True

    def draw(self, views: list[OutputDraw], w: int, h: int, dpr: float,
             samples: int | None = None) -> bool:
        """Deck 2 onto a frame texture per view, at that view's size and
        through its switches at full dim; each view it drew then carries the
        picture and `k`. `samples`: the first view's scene sample count. True
        when it drew. At `k` 0 nothing runs; a raise is said on `error` and
        costs the on-air deck nothing (the views carry no mix)."""
        self.drew = False
        k = self.k
        if k <= 0.0:
            return False
        self.resting = 0
        r = self.off_air.renderer
        try:
            hand_over(self.on_air.renderer, r)
            while len(self.targets) < len(views):
                self.targets.append(self.make_target(self.ctx))
            sizes = [draw_size(v.size, r.max_frame, True) for v in views]
            drawn = [OutputDraw(replace(v.switches, dim=1.0), sz, target=self.targets[i].fit(sz),
                          bg_alpha=v.bg_alpha, viewport=(0, 0, *sz),
                          samples=samples if i == 0 else None)
                     for i, (v, sz) in enumerate(zip(views, sizes, strict=True))]
            self._forget_shown()
            r.draw_outputs(self.off_air.view, w, h, dpr, drawn)
            self.first_ok = bool(drawn) and not drawn[0].error
            for i, (v, d) in enumerate(zip(views, drawn, strict=True)):
                if not d.error:
                    v.mix, v.mix_k = self.targets[i].tex, k
            self.error = next((d.error for d in drawn if d.error), "")
        except Exception as e:  # noqa: BLE001 — deck 2 must not cost the on-air deck
            self.error = f"{type(e).__name__}: {e}"[:160]
            return False
        self.drew = True
        return True

    def close(self) -> None:
        """Its frame textures let go (the render context current)."""
        for tgt in self.targets:
            tgt.release()
        self.targets = []
        self._forget_shown()

    def _forget_shown(self) -> None:
        """A `Preview` still showing a frame texture that has gone (a close, a
        resize) holds none: the page reads a black box, never a dead texture."""
        pv = self.shown
        if pv is not None and all(t.tex is not pv.tex for t in self.targets):
            pv.tex, self.shown = None, None
