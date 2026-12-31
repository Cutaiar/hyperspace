"""The render outputs as the OUTPUT page shows them, and the picture a
picture port shows, picked by name.

`read(surface, by)` is what the page draws: the master dim (``master``),
why the driver will not dim (``dim_error``), the size the scene draws at
(``size``), the overlay window (``window``: ``allowed``, why it is shut,
``gated``, and its ``error``; None with none), the graph in words
(``said``) and what it builds nowhere this frame (``dormant``), All outputs'
block (``all``), and a block per output nothing hides (``outputs``): its
number, name, title, whether it is drawn and why not (``missing``), its
present's ``error``, its own ``dim``, its picture port, and while drawn its
"shows:" line (``shows``), what it shows in words (``words``), why it is
black (``black``, "" when it is not) and where its hands come from
(``hands``), each seeing through the loaded patch's hands overlay groups
(`graph.overlay_composites`); then the first output's frame size (``frame``) and the output
that paces the loop (``pace``), and how many outputs the config lists
(``listed``), All outputs' block drawn while there is any; and whether this
Mac has displays' rows (``displays``: which display shows what, a window's
fullscreen being its display's). Every block reads the wired frame the
GRAPH page edits (`graphview.page_spec`).

`black(surface, by)` is the outputs the status line names on every page: those
drawn and black for a reason other than the master dim. Each output's
reason is kept while what it is made of is the same, so a frame that
changes nothing costs no words.

`choices(surface, by, port)` is what a picture combo offers for `port`
(`graphview.picture_choices`): the pick it shows now (``now``) and each
item as ``[name, words]``.

``picture`` (`id`: the port, ``show``: one of its choices by name) is a
graph verb (`engine.Surface._graph`): `graphview.set_picture` sets what the
port shows, one undo step on the graph's stack; a pick the port shows
already is refused, as it would land nothing. The ports are a window's
(``output.N.image``), All outputs' and the look-back's capture.

Reads are the ``panel`` role's alone, as the outputs are. Imports
`graphview` and `graph`; the slots and the overlay are duck-typed."""

from __future__ import annotations

import weakref
from typing import Any

from .. import graphview
from ..graph import (
    ALL_OUTPUTS,
    EMPTY,
    GROUND,
    bus_cuts_of,
    graph_words,
    hands_words,
    output_ports,
    overlay_composites,
    overlays,
    wire_words,
)
from .clients import PANEL
from .media import handle
from .refusal import BAD_VALUE, REFUSED, ROLE, Refusal

GROUND_WORDS = "nothing — its ground"
ALL_PORT = f"{ALL_OUTPUTS}.image"
CAPTURE_PORT = "lookback.image"
NO_PORT = ("picture names a picture port: a window's (output.N.image), {all} or {capture}, "
           "not {port!r}")
NO_CHOICE = "{port} shows none of {show!r}: it may show {choices}"
ALREADY = "{port} shows {show!r} already"


def shows_line(spec, n: int | None, slots=(), bus_cuts=None,
               groups: frozenset[str] = frozenset()) -> str:
    """The OUTPUT page's "shows:", read off the wired frame
    (`graphview.page_spec`: None is the factory frame): window `n`'s
    picture port — its own wire's source by its title (`graphview.
    label_of`: "Channel A"), "as All outputs" with no wire of its own, or
    "nothing — its ground" for a `ground` wire or nothing anywhere — the
    picture behind any hands overlay group laid over it (`groups`, its
    composites: `graphview.picture_now`). `n` None: All outputs' own picture. The mute is not read: it is the
    window's tick beside the words. `bus_cuts`: the loaded patch's
    wires — a window whose bus cable is cut shows nothing by it."""
    spec = graphview.page_spec(spec)
    alls = graphview.picture_now(spec, ALL_PORT, None, groups)
    if n is None:
        now = alls
    else:
        now = graphview.picture_now(spec, f"output.{n}.image", bus_cuts, groups)
        if now == graphview.AS_ALL and alls == graphview.NOTHING:
            now = graphview.NOTHING
    words = GROUND_WORDS if now == graphview.NOTHING else graphview.picture_label(
        spec, now, slots)
    return f"shows: {words}"


def output_shows(sw, master: float, wiring=None, n: int | None = None,
                 bus_cuts=None, groups: frozenset[str] = frozenset()) -> tuple[str, str]:
    """What one render output shows, in words, and why it is black ("" when
    it is not): words, no picture. Its window's picture mute (`sw`), with
    master × its own dim. The reasons: "nothing" (the picture muted, or
    nothing wired into it), "dim" (its own dim at 0), "master" (the MASTER
    fader at black — the status line already says "dim black").

    The words read the wires (None is the empty frame, `graph.EMPTY`): the
    picture behind any hands overlay group laid over it (`groups`, its
    composites: `graph.overlays`) — "scene", or its source "by a wire"
    where the output has a wire of its own — then where its hands come from
    (`graph.hands_words`: in the scene, over, a node's number when there
    are two, a blend that is not plainly over). `bus_cuts`, the bus wires: a window whose bus cable is
    cut is empty."""
    w = wiring if wiring is not None else EMPTY
    k = n if n is not None else 1
    src = output_ports(w, k, bus_cuts)["image"]
    own = float(sw.dim)
    if not sw.picture:
        return "black — its picture is muted", "nothing"
    if src is None:
        return "black — nothing is wired into it", "nothing"
    if own <= 0.0:
        return "black — dim 0", "dim"
    if master <= 0.0:
        return "black — master dim", "master"
    behind, passed = overlays(w.wires, src, groups)
    wire = next((x for x in w.wires if x.node == f"output.{k}" and x.src != GROUND), None) \
        if n is not None else None
    if behind is None:
        words = "hands" if passed else "ground"
    elif wire is not None:
        words = wire_words(type(wire)(behind, wire.dst)).partition(" shows ")[2] + " by a wire"
    else:
        words = "scene" if behind == "scene" else behind.replace(".", " ")
    hands = hands_words(w, k, bus_cuts, groups).removeprefix("hands: ")
    if hands != "none" and behind is not None:
        words += f" + hands {hands}"
    factor = min(1.0, master * own)
    if factor < 1.0:
        words += f" · {min(99, max(1, round(factor * 100)))}%"
    return words, ""


def dormant_lines(graph) -> list[str]:
    """What the built graph builds nowhere this frame (`Graph.dormant` —
    `dormant: wire acid.1 → output.3.image — no output 3 this frame`) and
    what it refused at build (`Graph.notes`); none with no graph."""
    dormant = getattr(graph, "dormant", None) or {}
    return ([f"dormant: {w}" for _, w in sorted(dormant.items())]
            + list(getattr(graph, "notes", None) or []))


def wired(deck: Any) -> tuple[Any, Any]:
    """(the renderer's wiring, the loaded patch's graph spec or None). With
    no renderer, the loaded patch's own wiring, what it would hand one; any
    piece missing reads as the empty frame (`graph.EMPTY`)."""
    gs = getattr(getattr(deck, "loaded_patch", None), "graph", None)
    wiring = (getattr(getattr(deck, "renderer", None), "wiring", None)
              or getattr(gs, "wiring", None) or EMPTY)
    return wiring, getattr(gs, "spec", None)


def _drawn(sl: Any) -> bool:
    return bool(getattr(sl, "drawn", sl.opened))


def _master(deck: Any) -> float:
    """The master dim; full with no such param."""
    reg = getattr(deck, "reg", None)
    dim = reg.get("output.dim") if reg is not None else None
    return float(dim.value) if dim is not None else 1.0


def _panel(by: Any) -> Refusal | None:
    if by.role != PANEL:
        return Refusal(ROLE, f"a {by.role} client may not read the outputs")
    return None


def _shown(surface: Any, deck: Any) -> tuple[list, list]:
    """(every output slot, those drawn or missing): a slot nothing shows
    and nothing is missing from says nothing."""
    slots = list(handle(surface, deck, "outputs") or ())
    return slots, [sl for sl in slots if _drawn(sl) or sl.missing]


def read(surface: Any, by: Any) -> dict[str, Any] | Refusal:
    """The outputs as the OUTPUT page draws them (see the module)."""
    if (why := _panel(by)) is not None:
        return why
    deck = surface.deck_of(by)
    rend = getattr(deck, "renderer", None)
    graph = getattr(rend, "_graph", None)
    win = handle(surface, deck, "output")
    slots_all, slots = _shown(surface, deck)
    master = _master(deck)
    wiring, spec = wired(deck)
    cuts = bus_cuts_of(getattr(deck, "loaded_patch", None))
    groups = overlay_composites(getattr(deck, "loaded_patch", None))
    frame = graphview.page_spec(spec)
    outs = []
    for sl in slots:
        pre = f"output.{sl.n}"
        block = {"n": sl.n, "name": sl.name or "", "title": graphview.label_of(pre, slots),
                 "drawn": _drawn(sl), "opened": bool(sl.opened), "missing": sl.missing or "",
                 "error": getattr(sl, "error", "") or "", "dim": float(sl.switches.dim),
                 "port": f"{pre}.image"}
        if block["drawn"]:
            words, black = output_shows(sl.switches, master, wiring, n=sl.n, bus_cuts=cuts,
                                        groups=groups)
            block.update(shows=shows_line(frame, sl.n, slots, cuts, groups), words=words,
                         black=black, hands=hands_words(wiring, sl.n, cuts, groups))
        outs.append(block)
    size = getattr(getattr(rend, "scene", None), "size", None)
    first = getattr(slots_all[0], "size", None) if slots_all else None
    return {
        "master": master,
        "dim_error": str(getattr(rend, "dim_error", "") or ""),
        "size": list(size) if size else None,
        "window": None if win is None else {
            "allowed": bool(getattr(win, "allowed", True)),
            "gated": str(getattr(win, "GATED", "")),
            "error": str(getattr(win, "error", "") or "")},
        "said": graph_words(spec, getattr(graph, "dormant", None)),
        "dormant": dormant_lines(graph),
        "all": {"port": ALL_PORT, "title": graphview.label_of(ALL_OUTPUTS),
                "hover": graphview.hover_of(ALL_OUTPUTS),
                "shows": shows_line(frame, None, slots, None, groups)},
        "outputs": outs,
        "frame": list(first) if first else None,
        "pace": next((sl.n for sl in slots_all if sl.opened), 1),
        "listed": len(slots_all),
        "displays": surface._rows(deck) is not None,
    }


def black(surface: Any, by: Any) -> list[int] | Refusal:
    """The drawn outputs black for a reason other than the master dim (see
    the module). An output's reason is kept while the wires (immutable, so
    by the object), the bus cuts (by value), its mute and dim, the master
    and `output_shows` itself (a hot reload's is new) are the same."""
    if (why := _panel(by)) is not None:
        return why
    deck = surface.deck_of(by)
    master = _master(deck)
    wiring, _ = wired(deck)
    cuts = bus_cuts_of(getattr(deck, "loaded_patch", None))
    groups = overlay_composites(getattr(deck, "loaded_patch", None))
    kept = _kept(surface, deck)
    out = []
    for sl in handle(surface, deck, "outputs") or ():
        if not _drawn(sl):
            continue
        sw = sl.switches
        of = (output_shows, sw.picture, sw.dim, master, cuts, groups)
        got = kept.get(sl.n)
        if got is None or got[0] is not wiring or got[1] != of:
            got = kept[sl.n] = (wiring, of, output_shows(
                sw, master, wiring, n=sl.n, bus_cuts=cuts, groups=groups)[1])
        if got[2] not in ("", "master"):
            out.append(sl.n)
    return out


def _kept(surface: Any, deck: Any) -> dict:
    """`black`'s kept reasons for `deck`'s outputs, by number, gone with the deck."""
    decks = surface.__dict__.setdefault("_black_kept", weakref.WeakKeyDictionary())
    try:
        return decks.setdefault(deck, {})
    except TypeError:               # a deck no weak reference reaches keeps nothing
        return {}


def is_port(port: Any) -> bool:
    """Is `port` a picture port a pick may set?"""
    if port in (ALL_PORT, CAPTURE_PORT):
        return True
    head, _, rest = port.partition(".") if isinstance(port, str) else ("", "", "")
    n, _, p = rest.partition(".")
    return head == "output" and n.isdigit() and p == "image"


def choices(surface: Any, by: Any, port: Any) -> dict[str, Any] | Refusal:
    """What a picture combo offers for `port` (see the module)."""
    if (why := _panel(by)) is not None:
        return why
    if not is_port(port):
        return Refusal(BAD_VALUE, NO_PORT.format(all=ALL_PORT, capture=CAPTURE_PORT, port=port))
    deck = surface.deck_of(by)
    _, slots = _shown(surface, deck)
    frame = graphview.page_spec(wired(deck)[1])
    cuts = bus_cuts_of(getattr(deck, "loaded_patch", None))
    groups = overlay_composites(getattr(deck, "loaded_patch", None))
    return {"now": graphview.picture_now(frame, port, cuts, groups),
            "choices": [[item, graphview.picture_label(frame, item, slots)]
                        for item in graphview.picture_choices(frame, port, deck.reg)]}


def check(spec: Any, reg: Any, port: Any, show: Any, bus_cuts: Any = None,
          groups: frozenset[str] = frozenset()) -> Refusal | None:
    """``picture`` on `port` showing `show`, checked against the loaded
    graph `spec`, the registry its channels are on, the bus cuts and the
    hands overlay groups' composites `groups`: why not, or None."""
    if not is_port(port):
        return Refusal(BAD_VALUE, NO_PORT.format(all=ALL_PORT, capture=CAPTURE_PORT, port=port))
    frame = graphview.page_spec(spec)
    picks = graphview.picture_choices(frame, port, reg)
    if show not in picks:
        return Refusal(BAD_VALUE, NO_CHOICE.format(port=port, show=show,
                                                   choices=", ".join(map(repr, picks))))
    if graphview.picture_now(frame, port, bus_cuts, groups) == show:
        return Refusal(REFUSED, ALREADY.format(port=port, show=show))
    return None
