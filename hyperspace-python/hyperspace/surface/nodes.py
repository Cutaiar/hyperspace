"""GRAPH's nodes on the control API: the verbs that add a node, set a render
node's setting and delete a node of the table or a bank, and the reads a
node's menu and the picker draw from.

The verbs, each a graph verb (a batch of its own, landing the graph section
and the loaded patch's layout in one undo step, `Surface._graph`'s rules):

- ``add_node``: a node of kind `id` (`graphview.add_picked`): a render node
  the picker lists (``of``: an effect's file, a slot's effect, a starter's
  key, the channels' switch's port), spliced into picture cable ``into``
  (``[from, to]``, as the edit layer names its ends; ``inlet``, the one of
  several) when given; a ``modifier`` of kind ``of``; an ``lfo`` or an
  ``env``; a ``macro`` (``of``, its id) brought on. ``at`` (``[x, y]``,
  layout units) is where it starts, a starter's run laid left to right from
  there: the loaded patch's layout takes each new node's place there, one a
  place is held for keeping it. The reply names the canvas ids it made
  (``nodes``) and the places it laid (``laid``).
- ``set_node``: render node `id`'s ``draw`` (a hands node), ``blend`` (a
  composite), ``device`` (a point cloud's role, "" none) or ``key`` (black
  is clear, true or false) (`graphview.set_node_setting`).
- ``drop`` on a modifier, a macro, an LFO or an envelope (`graphview.value_node`):
  it goes (`Edit.remove_node`): a modifier's chain closed over it, a macro's
  label and subscribers, a voice through its bank. A lane envelope is
  refused in the edit layer's words; a role other than the panel's may not.

The reads, values all:

- `node_menu`: what node `nid`'s menu offers (`graphview.node_settings` for
  a render node), whether it is a device the removal sheet takes
  (``removable``) and why its delete would be refused (``kept``, a dry
  ``drop``'s words, None when it may go).
- `modulators`: each bank's voices and why a voice may not be added
  (`graphview.bank_reading`), and the macros (`graphview.macro_reading`),
  each marked where it lands on param ``pid``.
- `lfo`: an LFO node's settings, phase and output this frame and its
  shape over one cycle, what its scope draws.
- `onto_refusals`: why no node may go onto each picture cable of the
  client's graph (`graphview.onto_refusal`), by cable id.
- `inlets`: the inlets a node of kind ``kind`` takes a cable's picture into.

Imports the edit layer and the package's `refusal`; the surface and the
deck are duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import graphview, undo
from . import graphread, media
from .clients import PANEL
from .commands import Command, finite
from .refusal import BAD_VALUE, BUSY, NO_NODE, REFUSED, ROLE, Refusal
from .rows import table_of

Landing = Callable[[], dict[str, Any]]
SETTINGS = ("draw", "blend", "device", "key")


def edit_on(surface: Any, deck: Any, dry: bool) -> Any:
    """The edit layer's `Edit` a node verb lands through on `deck`: its
    table, registry, router, graph section and loaded patch (as a spawn's),
    the meta controller's outputs named in its words."""
    e = surface.spawn_edit(deck)
    if e.table is None:
        e.table = table_of(deck)
    e.slots = media.handle(surface, deck, "outputs") or ()
    e.dry = dry
    return e


def _held(surface: Any, deck: Any) -> Refusal | None:
    stack = getattr(deck, "undo", None) or undo.watching(deck.reg)
    if stack is not None and stack.keeping:
        return Refusal(BUSY, f"a change is held on {surface.words(deck)} (a drag, a chase); "
                             "the graph's verbs wait until it is let go")
    return None


def _xy(cmd: Command) -> tuple[float, float] | None | Refusal:
    at = cmd.args.get("at")
    if at is None:
        return None
    if not isinstance(at, (list, tuple)) or len(at) != 2 or not all(finite(x) for x in at):
        return Refusal(BAD_VALUE, f"{cmd.verb} {cmd.id} takes at as [x, y], not {at!r}")
    return float(at[0]), float(at[1])


def check(surface: Any, by: Any, deck: Any, cmd: Command) -> Landing | Refusal:
    """`cmd`, ``add_node``, ``set_node`` or a ``drop`` of a value node, from
    client `by`, checked on `deck`: its landing, or why not (the module)."""
    lp = getattr(deck, "loaded_patch", None)
    render = cmd.verb == "set_node" or (cmd.verb == "add_node"
                                        and cmd.id not in graphview.VALUE_ADDS)
    if render and getattr(lp, "graph", None) is None:
        return Refusal(REFUSED, "no patch is loaded")
    if (why := _held(surface, deck)) is not None:
        return why
    if cmd.verb == "drop":
        return _drop(surface, by, deck, cmd)
    if cmd.verb == "set_node":
        return _set(surface, deck, cmd)
    return _add(surface, deck, cmd)


def _add(surface: Any, deck: Any, cmd: Command) -> Landing | Refusal:
    at = _xy(cmd)
    if isinstance(at, Refusal):
        return at
    of, into, inlet = cmd.args.get("of"), cmd.args.get("into"), cmd.args.get("inlet")
    if of is not None and not isinstance(of, str):
        return Refusal(BAD_VALUE, f"add_node {cmd.id} takes of as words, not {of!r}")
    if into is not None and (not isinstance(into, (list, tuple)) or len(into) != 2
                             or not all(isinstance(x, str) and x for x in into)):
        return Refusal(BAD_VALUE, f"add_node {cmd.id} takes into as [from, to], not {into!r}")
    if inlet is not None and (not isinstance(inlet, str) or not inlet):
        return Refusal(BAD_VALUE, f"add_node {cmd.id} takes inlet as words, not {inlet!r}")
    ends = tuple(into) if into is not None else None

    def run(e: Any) -> str | None:
        return graphview.add_picked(e, cmd.id, of, ends, inlet)

    why = run(edit_on(surface, deck, True))
    if why:
        return Refusal(REFUSED, why)

    def land() -> dict[str, Any]:
        e = edit_on(surface, deck, False)
        why = run(e)
        if why:
            raise RuntimeError(why)
        laid: dict[str, list[int]] = {}
        lp = getattr(deck, "loaded_patch", None)
        if at is not None and e.made and lp is not None:
            layout = getattr(lp, "layout", None)
            if layout is None:
                layout = lp.layout = {}
            starter = cmd.id == "starter"
            laid = {nid: xy for nid, xy in graphview.laid_out(e.made, starter, at).items()
                    if nid not in layout}
            layout.update(laid)
        return {"verb": cmd.verb, "id": cmd.id, "said": e.said, "nodes": list(e.made),
                "laid": laid, "epoch": surface.epoch_of(deck)}
    return land


def _set(surface: Any, deck: Any, cmd: Command) -> Landing | Refusal:
    what = next(k for k in SETTINGS if k in cmd.args)
    value = cmd.args[what]
    if what == "key" and not isinstance(value, bool):
        return Refusal(BAD_VALUE, f"set_node {cmd.id} takes key as true or false, not {value!r}")
    if what != "key" and not isinstance(value, str):
        return Refusal(BAD_VALUE, f"set_node {cmd.id} takes {what} as words, not {value!r}")

    def run(e: Any) -> str | None:
        return graphview.set_node_setting(e, cmd.id, what, value)

    why = run(edit_on(surface, deck, True))
    if why:
        missing = why.startswith("no ")
        return Refusal(NO_NODE if missing else REFUSED, why)

    def land() -> dict[str, Any]:
        e = edit_on(surface, deck, False)
        why = run(e)
        if why:
            raise RuntimeError(why)
        return {"verb": cmd.verb, "id": cmd.id, "said": e.said, "epoch": surface.epoch_of(deck)}
    return land


def _drop(surface: Any, by: Any, deck: Any, cmd: Command) -> Landing | Refusal:
    if by.role != PANEL:
        return Refusal(ROLE, f"{cmd.id} is the table's or a bank's; a {by.role}'s command may "
                             "not delete it")
    e = edit_on(surface, deck, True)
    if e.table is None:
        return Refusal(REFUSED, f"{surface.words(deck)} has no binding table")
    why = graphview.removal_refusal(e, cmd.id, _label(surface, by, deck, cmd.id))
    if why:
        return Refusal(REFUSED, why)

    def land() -> dict[str, Any]:
        e = edit_on(surface, deck, False)
        res = e.remove_node(cmd.id)
        why = str(res) if isinstance(res, graphview.Refusal) else None
        if why:
            raise RuntimeError(why)
        return {"verb": cmd.verb, "id": cmd.id, "said": f"deleted {cmd.id}",
                "epoch": surface.epoch_of(deck)}
    return land


def _view(surface: Any, by: Any, deck: Any) -> Any:
    """The edit layer's view of `deck` that `by`'s graph read is made from
    (`graphread.read`, read first when `by` has none); None with no router."""
    def held() -> Any:
        return surface.__dict__.get("graph_reads", {}).get((by.id, id(deck)))
    if held() is None and graphread.read(surface, by, deck, ()) is None:
        return None
    got = held()
    return got[1] if got is not None else None


def _label(surface: Any, by: Any, deck: Any, nid: str) -> str:
    """Node `nid`'s title as `by`'s graph draws it, else a voice's as its
    bank names it ("env 2"), else its id."""
    view = _view(surface, by, deck)
    n = view.node(nid) if view is not None else None
    if n is not None:
        return n.label
    hit = graphview.voice_of(nid)
    return f"{'LFO' if hit[0] == 'lfo' else hit[0]} {hit[1]}" if hit is not None else nid


# ---- the reads ----

def is_value_drop(cmd: Command) -> bool:
    """Is `cmd` a ``drop`` of a node of the table or a bank (this module's)?"""
    return cmd.verb == "drop" and graphview.value_node(cmd.id)


def node_menu(surface: Any, by: Any, deck: Any, nid: str) -> dict[str, Any]:
    """What node `nid`'s menu offers (the module): ``render`` (its
    settings, None for no render node), ``removable`` and ``kept``."""
    e = edit_on(surface, deck, True)
    listed = getattr(graphread.device_list(surface, deck), "devices", ()) or ()
    kept = None
    if graphview.value_node(nid):
        if e.table is None:
            kept = f"{surface.words(deck)} has no binding table"
        else:
            kept = graphview.removal_refusal(e, nid, _label(surface, by, deck, nid))
    return {"render": graphview.node_settings(e, nid) if e.graph is not None else None,
            "removable": graphview.device_removal(list(listed), nid) is not None,
            "kept": kept}


def modulators(deck: Any, pid: str | None = None) -> dict[str, Any]:
    """Each bank's voices and the macros, marked where they land on `pid` (the module)."""
    router = getattr(deck, "router", None)
    table = getattr(router, "table", None) or getattr(deck, "table", None)
    return {**{s: graphview.bank_reading(router, deck.reg, s, pid) for s in graphview.BANK_SCHEMES},
            "macros": graphview.macro_reading(table, deck.reg, pid)}


def lfo(deck: Any, nid: str, samples: int) -> dict[str, Any] | None:
    """LFO node `nid` of `deck`'s bank as its scope draws it, as values (the
    module): ``synced``, ``sync`` (its division's index), ``rate`` (Hz),
    ``depth``, the phase ``x`` and the output ``out`` this frame, and
    ``wave``, its shape at `samples` points of one cycle (``k / samples``)
    and once more at its end. None for no LFO there."""
    voice = graphview.voice_of(nid)
    if voice is None or voice[0] != "lfo":
        return None
    bank = graphview.bank_of(getattr(deck, "router", None), "lfo")
    lf = bank.voice(voice[1]) if bank is not None else None
    if lf is None:
        return None
    wave = [float(lf.wave_at(k / samples)) for k in range(samples)]
    wave.append(float(lf.wave_at(1.0 - 1e-9)))
    return {"synced": bool(lf.synced), "sync": int(lf.sync), "rate": float(lf.rate),
            "depth": float(lf.depth), "x": float(lf.x), "out": float(lf.out), "wave": wave}


def lfos(deck: Any, samples: int) -> list[dict[str, Any]]:
    """Every LFO of `deck`'s bank as the ribbon draws it: its node ``id``, its
    ``label``, the ``source`` a route reads it by, its phase ``x`` and its
    ``wave`` at `samples` points of a cycle and once more at its end (`lfo`)."""
    router = getattr(deck, "router", None)
    out = []
    for v in graphview.bank_reading(router, deck.reg, "lfo")["voices"]:
        got = lfo(deck, v["id"], samples)
        if got is not None:
            out.append({"id": v["id"], "label": v["label"], "source": v["pin"].partition(":")[2],
                        "x": got["x"], "wave": got["wave"]})
    return out


def onto_refusals(surface: Any, by: Any, deck: Any) -> dict[str, str]:
    """Why no node may go onto each picture cable of `by`'s graph, by cable
    id; a cable a node may go onto is not listed."""
    view = _view(surface, by, deck)
    if view is None:
        return {}
    e = edit_on(surface, deck, True)
    out = {}
    for c in view.cables:
        if c.kind == "render" and (why := graphview.onto_refusal(e, c)) is not None:
            out[c.id] = why
    return out


def inlets(kind: str) -> list[str]:
    """The inlets a node of `kind` takes a cable's picture into
    (`graphview.INSERT_PORTS`); none for a kind no cable takes."""
    return list(graphview.INSERT_PORTS.get(kind, ((), ""))[0])
