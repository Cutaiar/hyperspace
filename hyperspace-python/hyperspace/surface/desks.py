"""The first desk as the on-screen diagram draws it, read by a client in the
``panel`` role: the layer up, the rows lit on it, what each lit control says
and shows, what a click on a control would do, and what a picked control is
offered.

- `read`: a deck's table as the diagram draws it. Its
  structural part (the layer, the lit rows as tables, the FINE button's row)
  is built once a `mark`, a number that moves whenever the table's layer,
  serials or rows do; its live part (each lit control's words, light, value
  and node mode, the sequencer page's header, node mode's count) is read at
  every call. With no table, only the deck's words (``table`` false).
- `control`: what a click on control `source` would do now (the picked
  control's when `source` is None): whether the armed learn takes it, and
  why a click on a param could not put it there (`mappable`). None with no
  Learn.
- `offer`: the params a picked control is offered (`learn.ranked`), kept
  while the pick, the table, the macros and the loaded patch stand.
- `lines`: the table's MIDI rows as the panel lists them, a line each: the
  patch layer's rows, the patch-layer controls the loaded patch leaves dark
  (`unmapped`), and the meta controller's invariant and global rows; each
  with whether it is the picked control's line on the layer up.

The rules are the ones the MIDI adapter acts on: the layer up and the
invariant rows (`Bindings.active`), the FINE button giving way to a row on
it (`routing.fine_gives_way`), a row's light (`routing.led_shade`), and the
refusal Learn makes (`learn.blocked`). `says` is a row in the panel's words,
which the pad diagram prints too.

Imports `apc40` (the profile Learn names controls by), `learn`, `params`'
groups and `routing`, and `rows` for a line's words and the deck's table
(inside the functions that use it: `rows` imports `learns`, which imports
this module); the deck is duck-typed."""

from __future__ import annotations

from typing import Any

from .. import apc40, ddjflx4, learn
from ..groupwords import group_part, group_word
from ..params import PATCH_GROUPS, Kind
from ..routing import (
    FINE_PARAM,
    LAYER_WORDS,
    Binding,
    desk_target,
    factory_desk,
    fine_gives_way,
    layer_word,
    led_shade,
)

PAGE_OWNS = "the sequencer page owns this"
FINE_OWNS = "held, every knob moves a tenth as far"
# the FINE button as a row for the desk to draw: `midi.MidiIO` reads the
# button itself, so the table has no row on it
FINE_ROW = Binding(f"note:{apc40.FINE[1]}:{apc40.FINE[0]}", FINE_PARAM, "momentary",
                   feedback="led")
# What a few targets do, where their label alone does not say it on the
# desk: MASTER select and PAN only matter in overlay mode, which
# the output namespace's overlay must allow; STOP ALL reloads the current
# analyzer patch; QUANT walks the bank, not the preset list
DESK_WORDS = {
    "output.overlay": "Overlay (if config allows)",
    "output.passthrough": "Click-through (overlay)",
    "band.reload": "Reload analyzer patch",
    "preset.next": "Next bank patch",
    FINE_PARAM: "Fine (hold)",
}
# an enum `set` row whose choice's name alone does not say what the
# button does: the word goes before the name (the track-select row:
# "analyzer SUB" — the strip the device knobs follow under SHIFT)
SET_WORDS = {"band.select": group_word("band")}
# a `step` row's word where the param's label is too long for a small button
# at a size a person can read ("Band +1", the next band's strip)
STEP_WORDS = {"band.select": group_part("band").capitalize()}


# ---------------------------------------------------------------- the rules

def key(table: Any) -> tuple:
    """What changes the lit map: the table's layer, serials and rows — and the
    surface page's (its flips, and its rows, rebuilt when the lane or the
    length changes) and node mode's."""
    return (table.layer, table.layer_serial, table.desk_serial,
            getattr(table, "redraw_serial", 0), id(table.bindings), len(table.bindings),
            getattr(table, "rows_serial", 0),
            getattr(table, "page_serial", 0),
            id(table.page_rows) if getattr(table, "page", None) is not None else None,
            table.node_rows_serial())


def fine_row(table: Any) -> Binding | None:
    """`FINE_ROW`, or None where a row of the first desk's takes the button
    (`fine_gives_way`, over the rows `MidiIO.bindings` gives the adapter: a
    second desk's row on the same note is that desk's own)."""
    rows = (b for b in table.midi() if table.serves(None, b))
    return None if fine_gives_way(rows, *apc40.FINE) else FINE_ROW


def is_fine(table: Any, source: str) -> bool:
    """Is `source` the FINE button, as the table stands? It is reserved:
    neither learned nor picked."""
    return source == FINE_ROW.source and fine_row(table) is not None


def on_page(table: Any, source: str) -> bool:
    """Is `source` a control the surface page that is up holds?"""
    probe = Binding(source, "")
    return any(probe.overlaps(b) for b in getattr(table, "page_rows", ()))


def lit(table: Any) -> dict[str, Binding]:
    """{glyph: row} for every control the table lights now: the invariant
    rows and the up layer's (`Bindings.active`), enabled; the first row a
    control has wins, as on the device. An any-channel row lights every
    control it names."""
    out: dict[str, Binding] = {}
    for b in table.active():
        if not b.enabled:
            continue
        for c in apc40.controls(b.source):
            out.setdefault(c.glyph, b)
    return out


def filled_rows(table: Any, role: str | None = None) -> dict[int, bool]:
    """The rows node mode fills on a controller (`role`; None, the first
    desk), by `id`, each with whether it is on the other `Deck`."""
    rows = table.node_rows(role)
    if not rows:
        return {}
    away = bool(table.node_row_away(rows[0], role))
    return {id(b): away for b in rows}


def mappable(table: Any, source: str) -> str | None:
    """Why a click on a param could not put control `source` on it, or None
    when it can: the FINE button and a control the sequencer page holds are
    reserved, an invariant control is the meta controller's on both layers,
    and nothing is mapped while the global layer is up — what
    `Learn.learn_control` refuses, asked before the click."""
    cs = apc40.controls(source)
    name = apc40.named(source) or (cs[0].glyph if cs else source)
    if is_fine(table, source):
        return f"{name}: {FINE_OWNS}"
    if on_page(table, source):                  # (learn.blocked says "invariant" too)
        return f"{name}: {PAGE_OWNS}"
    why = learn.blocked(table, source)          # the rule `learn_control` refuses by
    return None if why is None else learn.blocked_words(name, why)


def empty(reg: Any, b: Any) -> bool:
    """Is this a `set` row on an enum that says which of its choices hold
    something (`Param.has`: the bank's `preset.select`), on a choice that
    holds nothing — a bank pad whose slot is empty? Such a pad is dark on
    the device and pressing it only says the slot is empty."""
    if b is None:
        return False
    p = reg.get(b.target)
    has = getattr(p, "has", None)
    if p is None or has is None or b.op != "set" or p.kind is not Kind.ENUM:
        return False
    try:
        return not has(round(b.value))
    except (TypeError, ValueError):
        return False


def says(reg: Any, b: Any) -> str:
    """What a lit row does, in the panel's words: a surface page's row → its
    own words ("L1·3"); a `set` row on an enum → that value's name (the bank
    row reads the loadable patches' names, an analyzer preset pad the
    preset's; `SET_WORDS` puts a word before it — "analyzer SUB"); a `step`
    row → the label and the step ("Brightness +3"); a toggle row on an enum,
    which steps it → the label, the value now and "next" ("SUB Transfer: SQ ·
    next"); a target in `DESK_WORDS` → its words; anything else → the param's
    label; a target the registry lacks (or a param with no label) → the id. A
    bank pad whose slot is empty says nothing (`empty`): ""."""
    if getattr(b, "words", ""):
        return b.words
    p = reg.get(b.target)
    if p is None:
        return b.target
    if b.op == "set" and p.kind is Kind.ENUM:
        if empty(reg, b):
            return ""
        names = p.names
        i = round(b.value)
        if 0 <= i < len(names) and names[i]:
            word = SET_WORDS.get(b.target)
            return f"{word} {names[i]}" if word else str(names[i])
    if b.op == "toggle" and p.kind is Kind.ENUM:
        return f"{p.label or b.target}: {p.text()} · next"
    if b.target in DESK_WORDS:
        return DESK_WORDS[b.target]
    if b.op == "step":
        return f"{STEP_WORDS.get(b.target) or p.label or b.target} {b.value:+g}"
    return p.label or b.target


def elsewhere(meta: Any, regs: Any, table: Any, deck: Any) -> str | None:
    """While the first desk plays another `Deck` than `deck`: the words that
    say so. None with no meta controller, or no such desk connected: one
    listed and unplugged plays nothing, though its pointer stands."""
    get = getattr(regs, "get", None)
    if meta is None or table is None or not callable(get):
        return None
    role = table.primary_role()
    p, desk = meta.pointers.get(role), get(role)
    if p is None or desk is None or getattr(desk, "status", None) != "connected" or p.deck is deck:
        return None
    return f"the desk plays {meta.deck_name(p.deck)}"


# ---------------------------------------------------------------- the reads

def row_table(b: Binding) -> dict[str, Any]:
    """Row `b` as the diagram draws it, a table."""
    return {"source": b.source, "target": b.target, "op": b.op, "value": b.value,
            "layer": b.layer, "feedback": b.feedback, "on": b.on, "kind": b.kind,
            "number": b.number, "words": getattr(b, "words", "") or "",
            "page": getattr(b, "shade", None) is not None}


def _lit(surface: Any, table: Any) -> tuple[int, dict[str, Binding], Binding | None,
                                            dict[str, dict[str, Any]]]:
    """(mark, {glyph: row}, the FINE row or None, {glyph: row as a table}),
    built once a `key`: per table, on the surface, so a hot reload keeps it."""
    kept = surface.__dict__.setdefault("desk_lit", {})
    k = key(table)
    hit = kept.get(id(table))
    if hit is None or hit[0] != k or hit[1] is not table:
        n = surface.__dict__["desk_marks"] = surface.__dict__.get("desk_marks", 0) + 1
        rows = lit(table)
        fine = fine_row(table)
        as_json: dict[int, dict[str, Any]] = {}
        tables = {g: as_json.setdefault(id(b), row_table(b)) for g, b in rows.items()}
        if len(kept) > 8:
            kept.clear()
        hit = kept[id(table)] = (k, table, n, rows, fine, tables)
    return hit[2], hit[3], hit[4], hit[5]


def shows(reg: Any, b: Binding, filled: dict[int, bool] | None = None) -> dict[str, Any]:
    """What row `b` shows now: its words, whether it is an empty bank slot,
    its light (`led_shade`, an LED row's), its param's norm and whether node
    mode fills it (on the other `Deck`: True)."""
    p = reg.get(b.target)
    shade = norm = None
    if p is not None:
        try:
            norm = max(0.0, min(1.0, float(p.norm)))
        except (TypeError, ValueError):
            norm = None
        if b.feedback == "led":
            try:
                shade = led_shade(b, p)
            except (TypeError, ValueError):
                shade = None
    return {"says": says(reg, b), "empty": empty(reg, b), "shade": shade, "norm": norm,
            "node": (filled or {}).get(id(b))}


def read(surface: Any, deck: Any, meta: Any, regs: Any) -> dict[str, Any]:
    """`deck`'s first desk as the diagram draws it (see the module); `meta`
    the meta controller and `regs` the device registry, which say which deck
    the desk plays. With no table, only the deck's words (``table`` false)."""
    table = getattr(deck, "table", None)
    on = getattr(meta, "panel", None)
    words = {"deck": meta.words(on) if meta is not None else "",
             "on_air": meta is None or on is meta.on_air,
             "away": elsewhere(meta, regs, table, on) or ""}
    if table is None:
        return {"table": False, **words}
    mark, rows, fine, tables = _lit(surface, table)
    reg = deck.reg
    nodes = table.node_rows()
    away = bool(table.node_row_away(nodes[0])) if nodes else False
    filled = {id(b): away for b in nodes}       # `filled_rows`, of the first desk
    live: dict[str, dict[str, Any]] = {}
    seen: dict[int, dict[str, Any]] = {}
    for g, b in rows.items():
        live[g] = seen.get(id(b)) or seen.setdefault(id(b), shows(reg, b, filled))
    page = getattr(table, "page", None)
    return {
        "table": True,
        "role": table.primary_role(),
        "mark": mark,
        "layer": table.layer,
        "layer_words": {lay: layer_word(lay) for lay in (*LAYER_WORDS, "global")},
        "rows": tables,
        "live": live,
        "fine": None if fine is None else {
            "row": row_table(fine), "glyphs": [c.glyph for c in apc40.controls(fine.source)],
            "live": shows(reg, fine, filled)},
        "page": page.header() if page is not None and hasattr(page, "header") else None,
        "node": None if not nodes else {"rows": len(nodes), "away": away},
        **words,
        "patch": getattr(getattr(deck, "loaded_patch", None), "current", None),
    }


def device_rows(deck: Any, role: str) -> dict[str, dict[str, Any]] | None:
    """What the FLX4 in `role` drives on `deck`, as its picture draws it:
    {control's unqualified source: what its row shows (`shows`)} over the rows
    up on that device, node mode's among them. None with no table."""
    table = getattr(deck, "table", None)
    if table is None:
        return None
    rows = [b for b in table.active(role) if b.enabled]
    filled = filled_rows(table, role)
    out: dict[str, dict[str, Any]] = {}
    for c in ddjflx4.LAYOUT:
        # (the Beat FX knob sends on whichever channel its switch picks)
        probe = Binding(c.source, "")
        hit = next((b for b in rows if Binding(b.bare, "").overlaps(probe)), None)
        if hit is not None:
            out[c.source] = shows(deck.reg, hit, filled)
    return out


def control(deck: Any, source: str | None = None) -> dict[str, Any] | None:
    """What a click on control `source` would do now, on `deck` (the picked control's, `source` None): ``picked`` the control a Learn has
    picked, ``learning`` the id it is armed on, ``desk`` whether the deck
    has a table; and of `source`, ``accepts`` whether the armed learn takes
    it, ``page`` and ``fine`` whether the sequencer page or the FINE button
    holds it, and ``why`` a click on a param could not put it there
    (`mappable`). None with no Learn."""
    lrn = getattr(deck, "learn", None)
    if lrn is None:
        return None
    picked = getattr(lrn, "control", None)
    source = picked if source is None else source
    table = getattr(deck, "table", None)
    out: dict[str, Any] = {"picked": picked, "source": source,
                           "learning": getattr(lrn, "learning", None), "desk": table is not None}
    if source is None or table is None:
        return out
    out.update(accepts=bool(lrn.accepts(source)), page=on_page(table, source),
               fine=is_fine(table, source), why=mappable(table, source))
    return out


def offer(surface: Any, deck: Any) -> dict[str, Any] | None:
    """What a picked control is offered on `deck`: `learn.ranked`
    over every param a desk control may take (`routing.desk_target`), this
    loadable patch's own first, ranked (``used``, [id, why]), then the rest by
    group (``rest``, [group, its word, [id, …]]), and each one's ``labels``. Built from
    the registry, the table and the library's group defaults, and kept while
    the pick, the table, the macros and the loaded patch stand. None with no
    table."""
    table = getattr(deck, "table", None)
    if table is None:
        return None
    lib = getattr(getattr(deck, "loaded_patch", None), "lib", None)     # `surface.library.library_of`
    k = (getattr(getattr(deck, "learn", None), "control", None), key(table),
         getattr(table, "macros_serial", 0),
         lib.current("loadable") if lib is not None else None)
    kept = surface.__dict__.setdefault("desk_offers", {})
    hit = kept.get(id(deck))
    if hit is not None and hit[0] == k and hit[1] is deck:
        return hit[2]
    reg = deck.reg
    params = [(p.id, p.group) for p in reg if desk_target(p)]
    defaults: dict[str, Any] = {}
    if lib is not None and lib.reg is not None:
        for g in PATCH_GROUPS:
            defaults.update(lib.defaults(g))
    routed = {b.target for b in table.routes() if b.enabled}
    routed |= {s.base for m in table.macros.values() for s in m.subs if s.base}
    on_desk = {b.target for b in table.desk() if b.enabled}
    # (whether the faces show a picture is the graph's wire)
    spec = getattr(getattr(getattr(deck, "loaded_patch", None), "graph", None), "spec", None)
    select = getattr(getattr(deck, "view", None), "selects", None)
    selects = select() if callable(select) else None
    # (a look-back's and the dream's knobs show while drawn)
    used, rest = learn.ranked(params, reg.snapshot(), defaults, routed, on_desk,
                              media=learn.faces_media(spec, selects), drawn=learn.drawn_of(spec))
    labels = {}
    for pid, _g in params:
        p = reg.get(pid)
        labels[pid] = p.label if p is not None and p.label else pid
    out = {"used": [[pid, why] for pid, why in used],
           "rest": [[group, group_word(group), list(ids)] for group, ids in rest],
           "labels": labels}
    if len(kept) > 8:
        kept.clear()
    kept[id(deck)] = (k, deck, out)
    return out


# ---------------------------------------------------------------- the desk lines

def patch_controls(table: Any) -> list[Binding]:
    """One factory row per control the profile's map puts on a layer: the
    controls a loadable patch may map (the invariant ones are the meta
    controller's)."""
    seen: set[str] = set()
    out = []
    inv = table.invariant_rows()
    for f in factory_desk(table.profile):
        if f.layer is None or f.source in seen or table.is_invariant(f, inv):
            continue
        seen.add(f.source)
        out.append(f)
    return out


def unmapped(table: Any) -> list[Binding]:
    """The patch-layer controls the loaded patch leaves dark: a factory row
    (`patch_controls`) no desk row overlaps."""
    rows = table.desk()
    return [f for f in patch_controls(table) if not any(b.overlaps(f) for b in rows)]


def control_name(table: Any, b: Binding) -> str:
    """The control a MIDI row names, in Akai's words where the table's profile
    has them ("track knob 3"), else the row's own ("MIDI CC 48 ch1")."""
    name = apc40.control_name(b.source) if getattr(table, "profile", None) == "apc40" else None
    return name or b.describe()


def line(table: Any, b: Binding) -> dict[str, Any]:
    """Row `b` as a desk line: its ``source``, ``target``, ``op``
    (`rows.op_words`), ``glyph`` (`rows.glyph`), ``name`` (`control_name`),
    ``says`` (the row's own name) and ``layer`` (None: invariant)."""
    from .rows import glyph, op_words
    return {"source": b.source, "target": b.target, "op": op_words(b), "glyph": glyph(table, b),
            "name": control_name(table, b), "says": b.describe(), "layer": b.layer}


def _signature(table: Any) -> tuple:
    """Everything the lines' structure reads: the profile (its factory map),
    the MIDI roles, and each row's fields: field values, never row identity,
    since a row may be edited in place."""
    return (table.profile, tuple(getattr(table, "midi_roles", ())),
            tuple((b.source, b.layer, b.enabled, b.target, b.op, b.value) for b in table.bindings))


def _structure(surface: Any, table: Any) -> dict[str, list[tuple[Binding, dict[str, Any]]]]:
    """The lines by section, each with its row, built once a `_signature`
    (finding the dark controls is a pairwise scan of the table), per table, on
    the surface."""
    kept = surface.__dict__.setdefault("routing_lines", {})
    sig = _signature(table)
    hit = kept.get(id(table))
    if hit is not None and hit[0] == sig and hit[1] is table:
        return hit[2]
    midi = table.midi()
    out = {"desk": table.desk(), "dark": unmapped(table),
           "invariant": [b for b in midi if b.layer is None],
           "global": [b for b in midi if b.layer == "global"]}
    built = {k: [(b, line(table, b)) for b in rows] for k, rows in out.items()}
    if len(kept) > 8:
        kept.clear()
    kept[id(table)] = (sig, table, built)
    return built


def lines(surface: Any, deck: Any, meta: Any, regs: Any) -> dict[str, Any] | None:
    """`deck`'s MIDI rows as the panel lists them: ``desk`` (the patch layer's
    rows), ``dark`` (the controls the loaded patch leaves dark: a factory row,
    its target not this patch's), ``invariant`` and ``global`` (the meta
    controller's), each a list of `line`, with ``exists`` (the registry has
    its target) and ``marked`` (it is the picked control's line on the layer
    up: a desk or dark line while the patch layer is up and the control is not
    invariant; an invariant row always; a global row while SHIFT is on);
    ``layer``, the layer up; ``picked``, the control a Learn has picked (None:
    none); and ``away``, the words that say the desk plays another deck
    (`elsewhere`), else "". None with no table."""
    from .rows import table_of
    table = table_of(deck)
    if table is None:
        return None
    built = _structure(surface, table)
    lrn = getattr(deck, "learn", None)
    picked = getattr(lrn, "control", None)
    mark = Binding(picked, "", "abs") if picked is not None else None
    layer = table.layer
    desk_up = mark is not None and layer == "preset" and not table.is_invariant(mark)
    reg = deck.reg
    out: dict[str, Any] = {"layer": layer, "picked": picked,
                           "away": elsewhere(meta, regs, table, getattr(meta, "panel", None)) or ""}
    for section, rows in built.items():
        up = desk_up if section in ("desk", "dark") else mark is not None
        out[section] = [{**ln, "exists": ln["target"] in reg,
                         "marked": bool(up and mark is not None and b.overlaps(mark) and (
                             section in ("desk", "dark") or b.layer is None or b.layer == layer))}
                        for b, ln in rows]
    return out
