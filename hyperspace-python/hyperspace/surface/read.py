"""What a client reads: a snapshot on request, the descriptions, an event
feed, and the fast feeds it subscribed to.

- **The snapshot** (`snapshot`) is the client's deck as it stands: every
  param's base, norm, readout and effective value, its performer where one
  owns it (`Bindings.owner`, in `Router.describe`'s words), whether the
  client may write it and whether a Learn is armed on it; the graph section
  as a save writes it, the routes, the running ramps, the open questions
  (`questions.Question`), the client's selection,
  the clients (each with its deck and its selection), the loaded patch's
  name, the lanes (`lanes`: each lane scheme's labels and the params each
  lane is routed to) and the clock (`tempo.reading`). It is stamped with the deck's graph epoch, the write
  serial and the event feed's sequence number, so a client knows which
  events it has already folded in. It is built only when asked for, on the
  frame thread.
- **The descriptions** (`describe`) are each param's record in the
  parameter surface's schema (`schema.param_record`), less the value it
  stands at, which the snapshot carries. They change only with the build and
  the graph, so a client fetches them once and again on a ``graph`` event.
  Asked for by id (`described`), they say besides what a control drawing
  each needs: its fader marks, its readouts at its ends, a taper's detents.
- **By shape** (`matching`, `wires`): the ids of the params whose id has a
  form, and what a node's picture is wired into, read at once: what a page
  asks of the params and the graph before it draws them.
- **The event feed** (`Watch`) says what changed, never values: a batch's
  writes and who sent them, the write serial moved, a deck's graph landed
  (its new epoch), a deck's table changed, a patch loaded or saved, a
  library verb landed (its verb and group), a ramp ended, a client came or
  went or selected another node, a question opened or was answered, a desk
  note or a pad button was pressed (``pressed``: its source as a row names it
  and the layer up on its desk, whatever rows took it, so a client's own
  bindings hear it), files were dropped on an output window (``dropped``:
  ``to`` the panel session that takes them in, which reads their paths by
  `Surface.take_dropped`), the recorder tried a start, stopped, failed or
  finished a file (``recorder``: whether it runs, the files it has finished,
  whether its last start failed (``error``), its line, the name of the file it records, and the names of the files it
  finished last, so a client finds its own; the surface's `recorder`), a deck's loaded patch was edited (``edited``: its
  ``name`` and whether it is now ``dirty``); and, said by the engine's watch
  on its panel process rather than by `Watch.observe` (`panelwatch.Watch.tick`),
  the panel process started, crashed, started again, was left down, was
  closed or stopped (``panel``: its ``state``, ``pid``, an exit's ``code`` or
  ``signal``, and its ``line``), and the programs that read this computer's
  hardware likewise (``source``, ``of`` what: `sourcewatch.Watch`). `Watch.observe` compares a few
  numbers once a frame, in the scene-setter slot: an idle engine costs that
  and nothing more. ``edited`` alone compares a whole patch
  (`LoadedPatch.signature`), and only while a client other than a panel is
  connected (a panel reads the library's ``dirty`` itself): at most once
  every `EDITED_S` of frame time while a write, the graph or the table
  moved, else every `EDITED_IDLE_S`; and at once when a patch loads or is
  saved. It is said when the patch differs from when it was last said, so
  an editing session is told at most once every `EDITED_S`, and the change
  that makes a clean patch dirty or a dirty one clean (a save, an undo
  back) is always told. The feed is a log of the last `EVENTS` events by sequence number; a
  ``serial`` or ``edited`` event takes the place of one of its kind (and
  deck) among such events at the log's end, so a steady writer (a ramp, a
  knob turned) holds one entry of each, not one a frame. A client
  whose place is not in the log (it fell behind, or its number is from
  another run) is told ``gap`` and reads a snapshot.
- **A shape** (`shape`) is what the catalog says of a shape node's form,
  by its index (`geometry.SHAPES`): its names, cell count, dimension,
  family, symmetry, corners and edges, and whether it is a fractal. The
  catalog is the build's, the same on every deck.
- **A fast feed** (`Feed`) is a client's subscription to a set of ids. Once
  a frame it holds, for each id that changed since it was last taken, the
  base's norm and value, the effective norm, whether a performer owns it,
  whether a Learn is armed on it and its readout (`entry`); `values` says the
  same of ids now, a client's first read: latest-wins, so a client that reads slowly drops
  frames, never falls behind. It is read in the scene-setter slot, so the
  effective value is the frame before's, as applied. It carries a source's
  lanes and an analyzer's spectrum the same way, by ids that name no param
  (`streams`).

`key_fires` asks whether the deck's live table takes a key press, so a
client's own key stands down for a row the owner learned onto it;
`key_chords` lists the table's key rows, which a client's own rows settle
a chord with.

Imports `writes`, `undo`'s `watched`, `params`' `Kind`, `routing`, `graphview`'s names of nodes,
the shape catalog (`geometry`, `catalog`, `fractal`), the package's `tempo`, and of the surface `clients`' roles, `schema` and `streams`; the surface
is duck-typed."""

from __future__ import annotations

import collections
import itertools
import re
import secrets
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from .. import catalog, fractal, geometry, graphview, undo, writes
from ..params import Kind
from ..routing import Binding, keys_fire
from . import streams
from .clients import CONTROLLER, PANEL
from .schema import SCHEMA as SURFACE_SCHEMA
from .schema import effect_spec, fader_marks, named_tapers, num, param_record, readout
from .tempo import reading

PROTOCOL_SNAPSHOT = "hyperspace.control/1+snapshot"
EVENTS = 512          # events kept for a client that reads late
LATEST = ("serial", "edited")   # news whose latest stands for the ones before it
EDITED_S = 1.0        # a loaded patch is compared at most this often, in frame time, while it moves
EDITED_IDLE_S = 5.0   # …and this often while nothing a frame marks moved (a node dragged)
COLUMNS = ("id", "base", "norm", "text", "value", "owner", "owner_words", "writable", "learning")


def decks_of(surface: Any) -> list[Any]:
    """Every deck a client can be on."""
    meta = surface.meta
    return list(meta.decks) if meta is not None else [surface.deck]


def table_mark(table: Any) -> tuple:
    """A cheap reading of a table that moves with every edit of its rows,
    macros, modifiers or listening tags, a row edited in place among them (any table's: a
    row's cells count edits by class): what a per-frame reader compares,
    never the rows."""
    rows = getattr(table, "bindings", None)
    return (id(rows), len(rows) if rows is not None else 0, getattr(table, "rows_serial", 0),
            getattr(table, "macros_serial", 0), getattr(table, "modifiers_serial", 0),
            *_listening(table), writes.edits(Binding))


def _listening(table: Any) -> tuple:
    """The table's tags as matched, and the inputs a person pointed."""
    matches = getattr(table, "matches", None)
    return (matches(), table.meta_table.inputs.pointed) if matches is not None else ()


def landing_of(deck: Any) -> Any:
    """What the deck's loaded patch last loaded or saved (`LoadedPatch.landing`)."""
    return getattr(getattr(deck, "loaded_patch", None), "landing", None)


def owners(table: Any) -> dict[str, Any]:
    """Each performed param's performer row, as `Bindings.owner` answers it
    (the first performer row on it), read in one pass over the rows, else what
    its listening tag matched (`Bindings.heard`)."""
    out: dict[str, Any] = {}
    for b in getattr(table, "bindings", None) or ():
        if b.is_performer:
            out.setdefault(b.target, b)
    heard = getattr(table, "heard", None)
    for b in heard() if heard is not None else ():
        out.setdefault(b.target, b)
    return out


def _value(p: Any) -> Any:
    try:
        return num(p.value) if p.kind is not Kind.TEXT else p.value
    except Exception:  # noqa: BLE001 — a getter that will not read now is said as nothing
        return None


def snapshot(surface: Any, by: Any) -> dict[str, Any]:
    """Client `by`'s deck as it stands (see the module)."""
    deck = surface.deck_of(by)
    table, router = deck.table, deck.router
    learning = getattr(getattr(deck, "learn", None), "learning", None)
    rows = []
    owner = owners(table)
    for p in sorted(deck.reg, key=lambda q: q.id):
        if p.kind is Kind.TRIGGER:
            continue
        b = owner.get(p.id)
        text = p.kind is Kind.TEXT
        try:
            base, norm, said = (p.base if text else num(p.base), None if text else num(p.norm),
                                p.text())
        except Exception:  # noqa: BLE001 — a getter that will not read now is said as nothing
            base = norm = said = None
        rows.append([p.id, base, norm, said, _value(p), None if b is None else b.source,
                     None if b is None else router.describe(b),
                     by.can_write(p), p.id == learning])
    landing = landing_of(deck)
    gs = getattr(getattr(deck, "loaded_patch", None), "graph", None)
    return {
        "schema": PROTOCOL_SNAPSHOT,
        "client": by.id, "role": by.role,
        "deck": surface.words(deck), "epoch": surface.epoch_of(deck),
        "serial": writes.serial(), "seq": surface.watch.seq, "run": surface.watch.run,
        "patch": landing[0] if isinstance(landing, tuple) and landing else None,
        "values": {"columns": list(COLUMNS), "rows": rows},
        "graph": getattr(gs, "doc", None),
        "routes": [b.to_json() for b in table.routes()],
        "ramps": [{"id": g.param.id, "client": g.client, "goal": num(g.goal), "over": num(g.length),
                   "unit": g.unit, "seen": num(g.seen)}
                  for g in surface.glides if g.deck is deck and not g.ended],
        "selected": getattr(by, "selected", None),
        "tempo": reading(getattr(deck, "clock", None)),
        "lanes": lanes(deck),
        "questions": [q.to_json(surface.words(q.deck)) for q in surface.asked.open.values()
                      if q.deck is deck],
        "clients": [{"id": c.id, "role": c.role, "deck": surface.words(surface.deck_of(c)),
                     "selected": getattr(c, "selected", None)}
                    for c in surface.clients.values()],
    }


def lanes(deck: Any) -> dict[str, list[dict[str, Any]]]:
    """Each lane scheme `deck`'s router names (`Router.labels`): its lanes in
    order, each its ``label`` and what it is routed to (``to``: each route's
    target param ``id``, ``op`` and whether it is ``enabled``), the routes
    read from the deck's live table as its router resolves their sources
    (`Router.lane`). A lane is read by routes alone (the referee refuses any
    other op on a lane source, `Bindings.refusal`), and a route is the loaded
    patch's (`routing.is_meta_row`): no row of the meta controller's desk
    reads a lane."""
    router = getattr(deck, "router", None)
    out: dict[str, list[dict[str, Any]]] = {
        str(sc): [{"label": str(n), "to": []} for n in names or ()]
        for sc, names in (getattr(router, "labels", None) or {}).items()}
    table = getattr(deck, "table", None)
    if not out or table is None or router is None:
        return out
    for b in table.routes():
        try:
            sc, i = router.lane(b.source)
        except Exception:  # noqa: BLE001, S112 — a source its router cannot read names no lane
            continue
        got = out.get(sc)
        if got is not None and 0 <= i < len(got):
            got[i]["to"].append({"id": b.target, "op": getattr(b, "op", None),
                                 "enabled": bool(getattr(b, "enabled", True))})
    return out


def describe(surface: Any, by: Any) -> dict[str, Any]:
    """Every param of client `by`'s deck as the parameter surface describes
    it, with whether `by` may write it; the value each stands at is the
    snapshot's."""
    deck = surface.deck_of(by)
    names = named_tapers()
    out = []
    for p in sorted(deck.reg, key=lambda q: q.id):
        rec = param_record(p, names)
        for k in ("default", "default_norm", "default_text", "default_error"):
            rec.pop(k, None)
        rec["writable"] = by.can_write(p)
        out.append(rec)
    return {"schema": SURFACE_SCHEMA, "deck": surface.words(deck),
            "epoch": surface.epoch_of(deck), "params": out}


def described(surface: Any, by: Any, ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """`ids` of client `by`'s deck, each as `describe` says it, with what a
    control drawing it needs besides: a continuous param's fader marks
    (``marks``: `schema.fader_marks`), its readouts at the ends it was
    declared with (``ends``) and its longest readout anywhere in its range
    (``widest``, over every detent of a taper): what a readout's room is
    measured by; a taper's value at each of its detents (``detents``), an alias's
    target as it stands (``target``), and whether the undo history keeps
    its base (``watched``: `undo.watched`).
    An id the deck lacks is left out."""
    deck = surface.deck_of(by)
    names: dict[int, str] | None = None      # built once, and only for a taper's name
    files = getattr(getattr(deck.reg, "fx_state", None), "files", None)
    out = {}
    for pid in ids:
        p = deck.reg.get(pid)
        if p is None:
            continue
        if p.taper is not None and names is None:
            names = named_tapers()
        rec = param_record(p, names or {})
        for k in ("default", "default_norm", "default_text", "default_error"):
            rec.pop(k, None)
        rec["writable"] = by.can_write(p)
        rec["watched"] = undo.watched(p)
        if p.alias:
            rec["target"] = real(deck.reg, p).id
        if p.kind is Kind.CONTINUOUS:
            rec["marks"] = fader_marks(p, effect_spec(p, files))
            rec["ends"] = [readout(p, p.lo), readout(p, p.hi)]
            said = [t for t in rec["ends"] if t is not None]
            if p.taper is not None:
                rec["detents"] = [num(p.taper.map(i)) for i in range(p.taper.steps + 1)]
                # an amount's ends are its shortest readouts ("0", "0.5"): the
                # widest is found over every detent
                said += [t for i in range(p.taper.steps + 1)
                         if (t := readout(p, p.taper.map(i))) is not None]
            rec["widest"] = max(said, key=len, default=None)
        out[pid] = rec
    return out


@dataclass
class Watch:
    """The event feed: what `observe` saw change, kept by sequence number."""

    seq: int = 0
    log: collections.deque = field(default_factory=lambda: collections.deque(maxlen=EVENTS))
    serial: int | None = None
    marks: dict[int, tuple] = field(default_factory=dict)       # id(deck) → (epoch, table, landing)

    held: dict[int, tuple] = field(default_factory=dict)        # id(deck) → the objects marked

    def say(self, event: dict[str, Any]) -> None:
        self.seq += 1
        kind = event.get("kind")
        if kind in LATEST:
            # the same news at the log's end is taken out: only the latest stands
            for k in range(len(self.log) - 1, -1, -1):
                e = self.log[k]
                if e.get("kind") not in LATEST:
                    break
                if e["kind"] == kind and e.get("deck") == event.get("deck"):
                    del self.log[k]
                    break
        self.log.append({"seq": self.seq, **event})

    @property
    def run(self) -> str:
        """This log's own name: a place read from another (an engine run
        before a restart) names nothing here, whatever its number."""
        return self.__dict__.setdefault("_run", secrets.token_hex(6))

    def since(self, seq: Any, run: str | None = None) -> dict[str, Any]:
        """The events after `seq`: ``{"seq": now, "run": …, "events": [...]}``,
        or a lone ``gap`` when the log does not hold the place `seq` names, or
        `run` names another log."""
        first = self.log[0]["seq"] if self.log else self.seq + 1
        if (isinstance(seq, bool) or not isinstance(seq, int) or not first - 1 <= seq <= self.seq
                or (run is not None and run != self.run)):
            return {"seq": self.seq, "run": self.run, "events": [{"seq": self.seq, "kind": "gap"}]}
        # from the log's end back to `seq`: a reader that keeps up reads only what is new
        new = list(itertools.takewhile(lambda e: e["seq"] > seq, reversed(self.log)))
        return {"seq": self.seq, "run": self.run, "events": new[::-1]}

    def observe(self, surface: Any) -> None:
        """Once a frame: say what moved since the last frame."""
        s = writes.serial()
        wrote = self.serial is not None and s != self.serial
        if wrote:
            self.say({"kind": "serial", "serial": s})
        self.serial = s
        edits = self.__dict__.setdefault("edits", {})     # id(deck) → `Edited`
        tracking = any(c.role not in (PANEL, CONTROLLER) for c in getattr(surface, "clients", {}).values())
        if not tracking:
            edits.clear()
        for deck in decks_of(surface):
            landing = landing_of(deck)
            files = getattr(getattr(deck.reg, "fx_state", None), "files", None)
            now = (surface.epoch_of(deck), table_mark(deck.table), id(landing),
                   (getattr(deck.reg, "serial", 0), id(files)))
            was = self.marks.get(id(deck))
            self.marks[id(deck)] = now
            # the objects whose ids are marked, kept alive so no other takes their id
            self.__dict__.setdefault("held", {})[id(deck)] = (
                getattr(deck.table, "bindings", None), landing, files)
            if tracking:
                self._edited(surface, deck, edits, wrote or now != was, now[2] != (was or now)[2])
            if was is None:
                continue
            words = surface.words(deck)
            if now[0] != was[0]:
                self.say({"kind": "graph", "deck": words, "epoch": now[0]})
            if now[1] != was[1]:
                self.say({"kind": "table", "deck": words})
            if now[2] != was[2]:
                name = landing[0] if isinstance(landing, tuple) and landing else None
                self.say({"kind": "patch", "deck": words, "name": name})
            if len(was) > 3 and now[3] != was[3]:
                self.say({"kind": "params", "deck": words})
        rec = getattr(surface, "recorder", None)
        if rec is not None:
            status = str(getattr(rec, "status", ""))
            mark = (bool(getattr(rec, "on", False)), getattr(rec, "finished", 0),
                    getattr(rec, "starts", 0), status.startswith("error"), status.startswith("starting"))
            was = self.__dict__.get("recorder")
            self.__dict__["recorder"] = mark
            if was is not None and mark != was:
                self.say({"kind": "recorder", "on": mark[0], "made": mark[1], "error": mark[3],
                          "starting": mark[4], "line": rec.line(),
                          "file": str(getattr(rec, "file", "")),
                          "done": [str(f) for f in getattr(rec, "done", ())]})
        tables = {id(t): t for deck in decks_of(surface)
                  if (t := getattr(getattr(deck, "table", None), "meta_table", None)) is not None}
        for t in tables.values():
            take = getattr(t, "take_presses", None)
            for source, layer in take() if take is not None else ():
                self.say({"kind": "pressed", "source": source, "layer": layer})


    def _edited(self, surface: Any, deck: Any, edits: dict[int, Edited], moved: bool,
                landed: bool) -> None:
        """Say ``edited`` of `deck` when its loaded patch differs from when it
        was last said: compared at once when `landed` (a load or a save),
        else at most every `EDITED_S` once something `moved`, else every
        `EDITED_IDLE_S`. The first look only notes where it stands."""
        # DEBT: edited-compares-the-whole-patch
        lp = getattr(deck, "loaded_patch", None)
        sign = getattr(lp, "signature", None)
        if lp is None or sign is None:
            return
        now = float(getattr(surface, "now", 0.0))
        ed = edits.get(id(deck))
        if ed is not None:
            ed.moved = ed.moved or moved
            due = now - ed.at
            if not landed and not (ed.moved and due >= EDITED_S) and due < EDITED_IDLE_S \
                    and due >= 0:
                return
        if ed is None:
            ed = edits[id(deck)] = Edited(None, False, now)
        ed.at, ed.moved = now, False
        try:
            sig = sign()
        except Exception:  # noqa: BLE001 — a patch that will not read now is looked at when next due
            return
        if ed.sig is None:
            ed.sig, ed.dirty = sig, bool(lp.is_dirty(sig))
            return
        same = undo.alike(sig, ed.sig)
        if same and not landed:
            return
        dirty = bool(lp.is_dirty(sig))
        flipped = dirty != ed.dirty
        ed.sig, ed.dirty = sig, dirty
        if not flipped and (same or landed):
            return          # a load is said by its own ``patch`` event
        self.say({"kind": "edited", "deck": surface.words(deck), "dirty": dirty,
                  "name": getattr(lp, "current", None)})


@dataclass
class Edited:
    """Where `Watch` last saw one deck's loaded patch: its signature (None
    until one read), whether it was dirty, the frame time it looked, and
    whether something has moved since."""

    sig: Any
    dirty: bool
    at: float
    moved: bool = False


def entry(p: Any, owned: bool, learning: bool) -> tuple[tuple, dict[str, Any]]:
    """What a fast feed says of `p`: (what it compares, what it sends) — the
    base's norm and value in its own units, the effective norm, whether a
    source rides it, whether a performer owns it, whether a Learn is armed on
    it, its readout, and while a source rides it the effective value's
    readout. A text param's value and readout are its words, its norms 0."""
    if p.kind is Kind.TEXT:
        words = "" if p.base is None else str(p.base)
        return (words, owned, learning), {
            "norm": 0.0, "value": words, "eff": 0.0, "modulated": False, "owned": owned,
            "learning": learning, "text": words}
    norm, eff, ridden = round(p.norm, 6), round(p.eff_norm, 6), bool(p.modulated)
    key = (norm, eff, ridden, owned, learning, p.lean)
    said = {"norm": norm, "value": _base(p), "eff": eff, "modulated": ridden,
            "owned": owned, "learning": learning, "text": p.text()}
    if ridden:
        said["eff_text"] = _eff_text(p)
    if p.lean:
        said["lean"] = round(p.lean, 3)
    return key, said


def _eff_text(p: Any) -> str:
    """The effective value's readout, in the param's own format."""
    v = p.value
    if p.kind is Kind.CONTINUOUS:
        return p.fmt(v)
    if p.kind is Kind.ENUM:
        names = p.names
        return names[v] if 0 <= v < len(names) else "—"
    if p.kind is Kind.TOGGLE:
        return "on" if v else "off"
    return ""


def real(reg: Any, p: Any) -> Any:
    """The param an alias stands for (`Registry.real`), where its base and
    its modulation live; `p` itself when it is none."""
    if p is None or not getattr(p, "alias", False):
        return p
    got = getattr(reg, "real", None)
    return p if got is None else got(p)


def _performer(deck: Any, b: Any) -> str:
    """Performer row `b`, in `Router.describe`'s words."""
    router = getattr(deck, "router", None)
    try:
        return router.describe(b) if router is not None else str(b.source)
    except Exception:  # noqa: BLE001 — a row its router cannot name is named by its source
        return str(getattr(b, "source", "a performer"))


def _base(p: Any) -> Any:
    v = p.base
    if p.kind is Kind.TOGGLE:
        return bool(v)
    if p.kind is Kind.ENUM:
        return int(v)
    return num(v)


def shape(i: Any) -> dict[str, Any] | None:
    """Shape `i` of the catalog (`geometry.SHAPES`, an index as a shape node's
    form holds it): its ``name``, ``alias``, ``cells`` (0: none counted),
    ``dims`` (3 or 4), ``family``, ``sym``, its ``corners`` and ``edges`` as
    its built geometry counts them (`geometry.geom`: a pentagram's crossings
    are no corners), and whether it is a ``fractal`` (`fractal.spec_of`).
    None: no shape has that index."""
    if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(geometry.SHAPES):
        return None
    sh, g = geometry.SHAPES[i], geometry.geom(i)
    return {"index": i, "name": sh.name, "alias": sh.alias, "cells": sh.cells,
            "dims": sh.dims, "family": sh.family, "sym": sh.sym,
            "corners": int(g.get("corners", g["n"])), "edges": int(g["m"]),
            "fractal": fractal.spec_of(i) is not None}


def shape_menu() -> list[dict[str, Any]]:
    """The catalog as a form's menu groups it (`catalog.menu`): each family
    with shapes, in the menu's order, its ``section`` (4D, 3D, Compound),
    ``family`` and ``shapes``, each its ``index`` and ``name``, in index
    order."""
    return [{"section": sec, "family": fam,
             "shapes": [{"index": i, "name": geometry.SHAPES[i].name} for i in ids]}
            for sec, fam, ids in catalog.menu()]


def shape_graph() -> dict[str, Any]:
    """The catalog as one graph (`catalog.graph`): its ``sections`` of
    families of shapes, each shape its ``index``, ``name``, ``alias``,
    ``sym``, ``dims`` and ``rank``, and the ``links`` between shapes:
    descent (``a`` the parent) and kin, each with ``how`` in words."""
    return catalog.graph()


def matching(surface: Any, by: Any, pattern: str) -> list[str]:
    """The ids of client `by`'s deck's params that `pattern`, a regular
    expression, matches whole, in the registry's order."""
    form = re.compile(pattern)
    return [p.id for p in surface.deck_of(by).reg if form.fullmatch(p.id)]


def wires(surface: Any, by: Any, node: str) -> list[dict[str, str]]:
    """What node `node`'s picture goes into in client `by`'s deck's loaded
    patch: each wire from it straight, its ``node`` and ``port``; none with
    no graph."""
    gs = getattr(getattr(surface.deck_of(by), "loaded_patch", None), "graph", None)
    spec = getattr(gs, "spec", None)
    if spec is None:
        return []
    return [{"node": w.node, "port": w.port} for w in spec.all_wires() if w.src == node]


def movers(surface: Any, by: Any, kinds: Iterable[str], held: str = "") -> list[dict[str, str]]:
    """The nodes of `kinds` in client `by`'s deck's loaded patch that a mover
    may target (`graphview.mover_targets`), in section order, `held` (the
    node a mover holds now) first where the graph has it not: each its
    ``id`` and ``label`` (`graphview.label_of`); none with no graph."""
    gs = getattr(getattr(surface.deck_of(by), "loaded_patch", None), "graph", None)
    names = graphview.mover_targets(getattr(gs, "spec", None), tuple(kinds))
    if held and held not in names:
        names = [held, *names]
    return [{"id": n, "label": graphview.label_of(n)} for n in names]


def feel(surface: Any, by: Any, scheme: str) -> dict[str, Any] | None:
    """Lane scheme `scheme`'s own feel on client `by`'s deck, as its router
    runs it (`Router.source_feel`: the axis's, the table's pad feel): a
    `motion.Motion`'s fields, ``mode``, ``atk``, ``rel``, ``dur`` and
    ``bounce``; None with no router."""
    router = getattr(surface.deck_of(by), "router", None)
    if router is None:
        return None
    m = router.source_feel(scheme)
    return {"mode": m.mode, "atk": float(m.atk), "rel": float(m.rel), "dur": float(m.dur),
            "bounce": float(m.bounce)}


def learning(surface: Any, by: Any) -> str | None:
    """The id a Learn is armed on, on client `by`'s deck; None: none is."""
    return getattr(getattr(surface.deck_of(by), "learn", None), "learning", None)


def _key_rows(surface: Any, by: Any) -> list[Any]:
    table = getattr(surface.deck_of(by), "table", None)
    return list(table.of("key")) if table is not None else []


def key_fires(surface: Any, by: Any, key: str, held: Iterable[str],
              beside: Iterable[str] = ()) -> bool:
    """Does client `by`'s deck's live table fire on key `key` pressed with the
    modifiers `held`, its chord settled with the modifiers `beside` the
    client's own rows on the key name (`routing.keys_fire`)? False for a deck
    with no table."""
    return keys_fire(_key_rows(surface, by), key, held, beside)


def key_chords(surface: Any, by: Any) -> list[list[Any]]:
    """Client `by`'s deck's key rows as [key name, [modifiers, sorted]]: what
    a client's own key rows settle a chord with."""
    return [[b.key_name.upper(), sorted(b.modifiers)] for b in _key_rows(surface, by)]


def values(surface: Any, by: Any, ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """What a fast feed would say of each of `ids` now: a client's first read
    of an id, before its feed has sent it, with who performs it besides
    (``owner``, in `Router.describe`'s words, or None), which a feed does not
    send. A stream's id (`streams`) says what its feed would. An id its deck
    lacks, a trigger, and a text param to a role other than the panel's (the
    one that sets it) are left out."""
    deck = surface.deck_of(by)
    owned = owners(getattr(deck, "table", None))
    learning = getattr(getattr(deck, "learn", None), "learning", None)
    out = {}
    for pid in ids:
        p = real(deck.reg, deck.reg.get(pid))
        if p is None and streams.is_stream(pid):
            got = _stream(surface, deck, pid)
            if got is not None:
                out[pid] = got[1]
            continue
        if p is None or p.kind is Kind.TRIGGER or (p.kind is Kind.TEXT and by.role != PANEL):
            continue
        try:
            said = entry(p, p.id in owned, pid == learning)[1]
            b = owned.get(p.id)
            said["owner"] = None if b is None else _performer(deck, b)
            out[pid] = said
        except Exception:  # noqa: BLE001, S112 — a param that will not read now is left out
            continue
    return out


@dataclass
class Feed:
    """One client's fast feed: the ids it watches, what it was last told of
    each, and what changed since it last took them (latest-wins)."""

    ids: tuple[str, ...] = ()
    told: dict[str, tuple] = field(default_factory=dict)
    waiting: dict[str, dict[str, Any]] = field(default_factory=dict)
    owners_at: tuple = ()
    owned: frozenset[str] = frozenset()
    streams: tuple[str, ...] = ()       # the watched ids that name a stream, not a param

    def read(self, deck: Any, surface: Any = None) -> None:
        """Once a frame: each watched id that changed, kept for `take`."""
        for sid in self.__dict__.get("streams", ()):
            got = _stream(surface, deck, sid, self.told.get(sid))
            said = None if got is None else got[1]
            if got is None or said is None or self.told.get(sid) == got[0]:
                continue
            self.told[sid], self.waiting[sid] = got[0], said
        mark = (id(deck), *table_mark(deck.table))
        if mark != self.owners_at:
            self.owners_at = mark
            self.owned = frozenset(owners(deck.table))
        learning = getattr(getattr(deck, "learn", None), "learning", None)
        for pid in self.ids:
            p = real(deck.reg, deck.reg.get(pid))
            if p is None or p.kind is Kind.TRIGGER:
                continue
            try:
                owned = p.id in self.owned
                now = ((str(p.base or ""), owned, pid == learning) if p.kind is Kind.TEXT
                       else (round(p.norm, 6), round(p.eff_norm, 6), bool(p.modulated), owned,
                             pid == learning, p.lean))
                if self.told.get(pid) == now:
                    continue
                now, said = entry(p, owned, pid == learning)
            except Exception:  # noqa: BLE001, S112 — a param that will not read now is skipped this frame
                continue
            self.told[pid] = now
            self.waiting[pid] = said

    def take(self) -> dict[str, dict[str, Any]]:
        out, self.waiting = self.waiting, {}
        return out


def subscribe(surface: Any, by: Any, ids: Iterable[str]) -> dict[str, Any]:
    """`by` watches `ids` from now on (none: it watches nothing): params, and
    streams (`streams`: a source's lanes, an analyzer's spectrum). An id its
    deck lacks, or a stream naming nothing there now, is said ``unknown``,
    and a trigger, which has no base to send, or a text param to a role other
    than the panel's (the one that sets it), ``unwatched``; neither is kept.
    A text param is sent to a panel as its words. Everything watched is sent
    once, whole."""
    deck = surface.deck_of(by)
    want = list(dict.fromkeys(ids))
    params = {i: deck.reg.get(i) for i in want}
    known = [i for i, p in params.items() if p is not None and p.kind is not Kind.TRIGGER
             and (p.kind is not Kind.TEXT or by.role == PANEL)]
    flows = [i for i, p in params.items()
             if p is None and streams.is_stream(i) and streams.known(surface, deck, i)]
    watched = known + flows
    by.feed = Feed(tuple(known), streams=tuple(flows)) if watched else None
    return {"ids": watched,
            "unknown": [i for i, p in params.items() if p is None and i not in flows],
            "unwatched": [i for i, p in params.items() if p is not None and i not in known]}


def _stream(surface: Any, deck: Any, sid: str,
            unless: tuple | None = None) -> tuple[tuple, dict[str, Any] | None] | None:
    """`streams.read`, a stream that will not read now taken as not there."""
    try:
        return streams.read(surface, deck, sid, unless)
    except Exception:  # noqa: BLE001 — a stream that will not read now is skipped this frame
        return None


def spectra_watched(surface: Any) -> set[str]:
    """Every spectrum id some client's feed watches."""
    return {sid for c in surface.clients.values()
            for sid in getattr(getattr(c, "feed", None), "streams", ())
            if sid.startswith(streams.SPECTRUM)}
