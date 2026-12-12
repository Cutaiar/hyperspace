"""The ROUTING page — one page over the loaded patch.

Top to bottom: the **head** (the loaded patch's name, its dirty dot,
save / as over it — a factory one gets a user shadow, `Library.overwrite`
— and the desk's layer, PRESET or GLOBAL, SHIFT's latch; then what the
last learn did, a refusal in the warning colour, and the notes of the
last load: the desk rows it dropped for sitting on an invariant control,
the routes the referee refused); then a pointer line, "routes and
modifiers: the GRAPH page" (the routes and the MODIFIERS strip are drawn
there: a route's row below is drawn by GRAPH's side pane, a modifier's
block by `modifier_block`; their functions live here), the filter beside it; then,
in one scrolling child, the **desk** (the patch layer: one line per row — the
control in Akai's words, its target, its op, × — and one dimmed line per
patch-layer control the loadable patch leaves dark), the **macros** (each knob
with its label and its base / depth subscribers) and the **meta controller**
(the invariant and global-layer MIDI rows, read-only: bindings.json's,
never learned or edited here).

Every edit here changes the live table — the routes, the desk, the
macros — and so the loaded patch's dirty dot (`LoadedPatch.signature`);
**no file is written**. Only a save (this head's, the PRESETS page's
strip, ⇧F) writes the loadable patch. New desk rows come from Learn (right-click
a control, then move a knob or button — midi.py's `_learned`).

The routes. Rows are the router's `push` / `position` routes from
an analyzer's `lane@<id>:i` (and `ext:i` / `hand:<name>` when the bridge / hands feed
them), two lines each:

  [on] source        target ▾        feel   op ▾        ×
       depth ──────── rest  × scale ▾   ▮▮▮▯▯│ live
       atk ───── rel ─────          (a feel of the row's own only)

The feel chip (motion.py) cycles auto → follow → spring → still: auto is
the source's own feel (the pad's, for a stick), still is none at all, and
follow / spring are the row's own, with their knobs on a third line —
attack and release about rest, or a spring's loadable patch, perceptual duration
and bounce — and on a fourth, the row's width, its shape and the feel
working live beside it: the reading and what the feel makes of it
(ui_feel).

The target is a searchable combo over every modulatable param, grouped
by registry group; depth is signed — ±1 in norm units for `push` (1 puts
a lane at the asymptote on the param's end stop), a fraction of the
throw for `position`; `rest` (push rows only) is the source reading that
pushes nothing — normally the source's own, what its adapter publishes
in `Router.rests`, shown dimmed; dragging it makes the row's own number,
"auto" gives it back; scale names the meta controller's attenuator — a **shared meta**
param (an analyzer's drive, `band.<id>.gain`) — or none, never a performance
param: a macro scales a route as its depth
subscriber, shown read-only as a "× macro.N" chip. No
route lands on a meta param (`route_target`: tuning
happens before the show), so the combo does not offer one and the param's
menu says why. The live bar is the
source's normalized reading (white) with a red hairline at the target's
effective norm, so a route can be read working. Edits land on the table
at once (the router reads it every frame) — nothing here is copied.

The macros (`macro.1–8`): each knob is the panel's
ordinary compact slider, so a performer can own one (right-click: Learn,
Route a lane here…) and its readout shows `base → effective` while it
does, beside its label (editable) and its subscribers. A macro does
nothing of its own; it acts through them: a **base** subscriber sets a
param's base to from + m · (to − from) along its fader whenever the
macro's base moves — a patch param's only, which is all its picker
offers (`base_targets`: a loadable patch never moves a meta controller base); a **depth** subscriber runs a route at depth ×
(from + m · (to − from)), one frame behind whatever moves the macro. A
param two macros base-subscribe is marked on both lines — the last write
wins. Each edit of a macro is a table verb (``label_macro``, ``add_sub``,
``edit_sub``, ``remove_sub``), one undo step, through the table's macro
doors, which re-land the base subscribers.

One performer per target: the table's referee (`routing.Owned`) refuses
a row on a target another enabled row performs, and the refusal is a
question — the Replace / Keep prompt, an imgui modal the panel draws
before anything else, on every page and with the panel hidden (`modal`,
first thing in `Panel.draw`): "Brightness is already performed by R
height positions — Replace / Keep". Every edit here is a table verb the
panel's client lands at once (`edit`, `drag`: ``route``, ``enable``,
``move``, ``tune``, ``gate``, ``unmap``), one undo step each, and one that
lands on a taken target, or beside a pair's mapping, is a question the
engine asks (`surface.questions`), drawn and answered here
(`route_asked`, `answer_route`); *Replace* lands through
`Bindings.replace_owner`, which removes whoever owns the target *when the
answer comes*. A hand learn the MIDI (`learn.Learn`) had to hold
(`panel.learn.pending`) is the same question, read off the Learn
(`_question`, `prompt`); GRAPH's cable road holds its own (`ask`,
`ask_pair`). `answer` settles whichever is up; *Replace* changes the
loaded patch's routes and writes no file. The owner is named the way its
adapter names it (`Router.describe`). Rows a loadable patch had to drop for the same
reason (`table.dropped`) are listed under the header until the next edit.

The filter: one text field flush right on the pointer line. While it
holds text, only the lines that match are drawn — in every section (and
a line a widget is in use on, until it is let go: `_shown`) — and the
pointer to GRAPH gives way to "3 of 41 rows" in red, a × beside the
field clearing it. Lower-case; every typed word must be somewhere in what
the line says (`matches`): a desk, dark or meta controller line's glyph, Akai's name,
source and (mapped) target and label; a macro's id, label and
subscribers — a macro that matches is drawn whole. The text is UI state
(`_state(panel)["find"]`): not a param, not saved, not in a loadable patch, not
an undo step, gone at restart; a loadable patch load leaves it. A hidden line
keeps its place in the unfiltered list as its imgui id, so a × removes
the row it is on. Section titles are always drawn.

The loadable patch holds the routes, and the ones that shipped are
loadable patches on the PRESETS strip.

The panel reaches the router through `panel.router`, which app.py is
meant to set; until it does, the table is found through the MIDI
adapter (it shares it) and a Router is made over it — everything works
but the bridge's `ext` feeds, which that router never sees. Right-click
on any widget elsewhere offers "Route a lane here…" (`ctx_item`): a
`lane@<id>:<selected band>` of the analyzer the desk controls → that param `push`
route at `learn.LANE_DEPTH`
(the calm depth a band lane lands at everywhere), and the page opens on it.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import replace
from types import SimpleNamespace

from imgui_bundle import imgui

from . import apc40, motion, ui, ui_client, ui_feel, ui_loadable, undo
from .groupwords import group_word
from .learn import (
    CANCEL,
    KEEP_BOTH,
    LANE_DEPTH,
    META_UNDO,
    TAKE_OVER,
    PairAsk,
    pair_lines,
    settle_pair,
    withdrawn_words,
)
from .library import LOADABLE
from .modifiers import KINDS as MOD_KINDS
from .modifiers import PARAMS as MOD_PARAMS
from .modifiers import Modifier, smooth_motion
from .motion import Motion
from .params import Kind, Param, is_shared_meta_id, part_of
from .routing import (
    OP_WORDS,
    QUALIFIER,
    SAVE_PARAM,
    SHIFT_PARAM,
    TURN_OP,
    Binding,
    Router,
    Sub,
    base_refusal,
    base_scheme,
    base_sub,
    factory_desk,
    is_meta_row,
    meta_refusal,
    whole_circle,
)
from .surface import Command
from .surface.questions import wire_sides

NAMING = "routing.preset"  # the head's save as name field (ui_loadable._name_field)
DEPTH_MOD = 1.0           # ±, the depth slider's throw
# the op chip cycles push ↔ position, or position ↔ turn from a whole-circle
# lane (`_next_op`); what each one's depth means
OP_CHIP = {"push": "push", "position": "pos", "turn": "turn"}
NEXT_OP = {"push": "position", "position": "push", "turn": "position"}
DEPTH_TIP = {"push": " — 1 is the full throw at a lane's asymptote",
             "position": " — a fraction of the target's throw; 1 is all of it",
             "turn": " — of the target's throw per whole turn of the source; 1 is one for one"}
BAR_W = 56.0
SRC_W = 84.0             # the source combo: a lane's number and name
DEPTH_W = 112.0
REST_W = 44.0            # the push row's rest field
AUTO = "auto"            # the chip that gives a push row its source's rest back
GATE_W = 62.0            # the pinch-gate combo on line 2
MACRO_LABEL_W = 22.0     # a knob's number beside it; the section says "macros"
MACRO_NAME_W = 96.0      # a macro's editable label
MACRO_SLIDER_MIN = 60.0  # the knob's slider beside the chips, or the chips under it
SUB_W = 58.0             # a subscriber's from / to fields
CONTROL_W = 56.0         # the desk and meta controller lines' control column: a glyph
INDENT = 18.0            # a subscriber line under its macro
PROMPT = "replace##routing"   # the Replace / Keep modal's popup id
PROMPT_W = 360.0
FIND_W = 120.0           # the filter field on the pointer line
POINTER = "routes and modifiers: on the canvas"
POINTER_TIP = ("The routes and the modifiers are edited on the canvas now — drag a "
               "cable, select it for its row in the selection section")
# the feel chip (motion.py) cycles auto → follow → spring → still → auto:
# auto is the source's own feel (Router.feel_of), still turns even that off
FEEL_CYCLE = (None, "follow", "spring", "off")
FEEL_CHIP = {None: "auto", "follow": "follow", "spring": "spring", "off": "still"}
FEEL_W = 112.0           # each of the feel line's two knobs, at most
SPRING_W = 96.0          # a spring's loadable patch combo before them, at most
FEEL_PLOT_H = 44.0       # the feel's live plot, the line under them, the row's width
SMOOTH_PLOT_H = 56.0     # a smooth modifier's, under its params in GRAPH's side pane
NO_MATCH = "no row matches"
LABEL_LINGER = 1.0       # s without a keystroke that ends a macro label's typing, one step


# ---- state on the panel ----

def _state(panel) -> dict:
    st = getattr(panel, "_routing_state", None)
    if st is None:
        st = panel._routing_state = {"error": "", "filter": "", "prompt": None}
    # the page's filter; "filter" is the param combo's find
    # field. setdefault: a state dict from before a hot reload has no key
    st.setdefault("find", "")
    # a line in use is not filtered away under the hand (`_shown`): the
    # lines drawn last frame, this frame's, and whether a widget is in use
    st.setdefault("kept", set())
    st.setdefault("drawn", set())
    st.setdefault("hold", False)
    return st


# ---- the filter: which lines the page draws ----

def matches(panel, router, text: str, *hay: str) -> bool:
    """Does a line that says `hay` pass the filter `text`? Lower-case;
    `text` is split on spaces and every word must be a substring of some
    string in `hay`. An empty filter passes everything. Pure: nothing is
    read from `panel` or `router` (what a line says is its caller's —
    `route_hay`, `control_hay`, `macro_hay`)."""
    words = text.lower().split()
    if not words:
        return True
    said = "\n".join(h for h in hay if h).lower()
    return all(w in said for w in words)


def _shown(panel, router, key, hay, *args) -> bool:
    """Is this line drawn? Every line while the filter is empty (nothing is
    asked of the line then: `hay(panel, router, *args)` is not called);
    else a line that `matches` — and a line that was drawn last frame, for
    as long as a widget is in use or a popup is open (`st["hold"]`, set
    where the field is drawn), so a row being edited does not vanish under
    the hand the moment the edit stops it matching (a macro's label
    retyped, a target picked, a depth dragged). `key` names the line
    across frames."""
    st = _state(panel)
    if not st["find"].strip():
        return True
    hit = (matches(panel, router, st["find"], *hay(panel, router, *args))
           or (st["hold"] and key in st["kept"]))
    if hit:
        st["drawn"].add(key)
    return hit


def _label(panel, pid: str | None) -> str:
    """`pid`'s label as the engine describes it; "" for none."""
    client = ui_client.of(panel) if pid else None
    got = client.describe(pid) if client is not None else None
    return str(got.get("label") or "") if got else ""


# ---- the picked desk control: its line is framed, and scrolled to ----

def goto(panel, source: str) -> None:
    """Scroll the rows' child to the line of the control `source` names
    and mark it. Clears the filter, so the line is never hidden.

    It does not change the page: with ROUTING open the
    rows scroll on this frame's draw; if not, when ROUTING is next opened
    while that control is still picked (`Learn.control`). The line is the
    control's row on the layer that is up — a patch row in the desk
    section, its "unmapped — dark" line for a dark loadable patch control, an
    invariant or global row in the meta controller section. A control dark on the
    global layer has no line: nothing scrolls."""
    st = _state(panel)
    st["goto"] = source
    st["find"] = ""
    st["unfind"] = True         # …over the field's own edit buffer too (`_find_field`)


def _pick_row(panel) -> Binding | None:
    """The picked desk control (`Learn.control`) as a row to compare lines
    with (`Binding.overlaps`), or None; a `goto` for a control no longer
    picked is dropped."""
    st = _state(panel)
    source = getattr(getattr(panel, "learn", None), "control", None)
    if st.get("goto") is not None and st["goto"] != source:
        st["goto"] = None
    st["marked"] = 0            # lines framed this draw (the tests read it)
    if source is None:
        st["mark"] = None
    elif getattr(st.get("mark"), "source", None) != source:
        st["mark"] = Binding(source, "", "abs")
    return st.get("mark")


def _heading(title: str, note: str) -> None:
    """A section's micro title and its note: beside it where the room holds both, else
    under it, wrapped at the pane's edge (`graph.SIDE_MIN` is 240 px)."""
    room = imgui.get_content_region_avail().x
    ui._micro(title)
    gap = imgui.get_style().item_spacing.x
    if ui._micro_width(title) + gap + imgui.calc_text_size(note).x <= room:
        imgui.same_line()
    imgui.push_text_wrap_pos(0.0)
    imgui.text_disabled(note)
    imgui.pop_text_wrap_pos()


def is_line_of(table, b: Binding, mark: Binding | None, section: str) -> bool:
    """Is the line of row `b`, in `section` ("desk": a patch row or a dark
    line; "meta": an invariant or global row), the picked control's
    line? Its control must be the picked one, on the layer that is up: a
    desk line while the patch layer is up and the control is not
    invariant; an invariant row always; a global row while SHIFT is on."""
    if mark is None or not b.overlaps(mark):
        return False
    if section == "meta":
        return b.layer is None or b.layer == table.layer
    return table.layer == "preset" and not table.is_invariant(mark)


def _mark_line(panel, table, b: Binding, section: str, y0: float) -> None:
    """After a desk or meta controller line is drawn (`y0`: where it began): the
    picked control's line gets the red frame for as long as it is picked,
    and a pending `goto` scrolls the rows' child to it, once. The scroll
    is the child's (`##routes`): the page itself never scrolls."""
    st = _state(panel)
    if not is_line_of(table, b, st.get("mark"), section):
        return
    start = imgui.get_cursor_screen_pos()       # the next line's start: this line's left edge
    y1 = start.y - imgui.get_style().item_spacing.y
    x1 = start.x + imgui.get_content_region_avail().x - 1
    # the frame stands a little left of the line's first letter: the
    # child's clip is widened that much for it (and only across: a line
    # scrolled half out of the child is still cut at the child's edge)
    pos, dl = imgui.get_window_pos(), imgui.get_window_draw_list()
    imgui.push_clip_rect(imgui.ImVec2(pos.x - 6, pos.y),
                         imgui.ImVec2(pos.x + imgui.get_window_width(),
                                      pos.y + imgui.get_window_height()), False)
    dl.add_rect(imgui.ImVec2(start.x - 5, y0 - 1), imgui.ImVec2(x1, y1 + 1),
                ui.u32(ui.RED), 4.0, 1.5)
    imgui.pop_clip_rect()
    st["marked"] = st.get("marked", 0) + 1
    if st.get("goto") is not None:
        imgui.set_scroll_here_y(0.3)
        st["goto"] = None


def route_hay(panel, router: Router, b: Binding) -> tuple[str, ...]:
    """What a route says: its sentence in its adapter's words, its source,
    its target and the target's label."""
    return (router.describe(b), b.source, b.target, _label(panel, b.target))


def control_hay(panel, router: Router, b: Binding, mapped: bool = True) -> tuple[str, ...]:
    """What a desk, dark or meta controller line says: the glyph, Akai's name, the
    source, and — a mapped line — the target and its label (a dark line's
    `b` is the factory's row: its target is not this loadable patch's)."""
    table = router.table
    hay = (control_glyph(table, b), control_name(table, b), b.source)
    return (*hay, b.target, _label(panel, b.target)) if mapped else hay


def macro_hay(panel, router: Router, p: Param) -> tuple[str, ...]:
    """What a macro says: its id, its label, and each subscriber's param
    (and its label) or route (as the subscriber's combo names it)."""
    m = router.table.macros.get(p.id)
    hay = [p.id, m.label if m is not None else ""]
    routes = router.table.routes() if m is not None and m.subs else []
    for s in (m.subs if m is not None else []):
        if s.depth is not None:
            hay += [s.depth[0], s.depth[1]]
            hay += [router.describe(r) for r in routes if (r.source, r.target) == s.depth]
        else:
            hay += [s.base, _label(panel, s.base)]
    return tuple(hay)


def _meta_rows(table) -> tuple[list[Binding], list[Binding]]:
    """The meta controller's MIDI rows: (invariant, global layer)."""
    midi = table.midi()
    return [b for b in midi if b.layer is None], [b for b in midi if b.layer == "global"]


def found(panel, router: Router) -> tuple[int, int]:
    """(lines the filter leaves, lines there are) over the whole page: the
    desk's rows and its dark controls, the macros, the meta controller's rows,
    the sinks (the routes and the modifiers are GRAPH's)."""
    text, table = _state(panel)["find"], router.table
    hays = [control_hay(panel, router, b) for b in table.desk()]
    hays += [control_hay(panel, router, f, mapped=False) for f in unmapped(table)]
    hays += [macro_hay(panel, router, p) for p in panel.reg.group("macro")]
    inv, glob = _meta_rows(table)
    hays += [control_hay(panel, router, b) for b in (*inv, *glob)]
    hays += [sink_hay(panel, router, b) for b in table.sinks(enabled=False)]
    return sum(matches(panel, router, text, *h) for h in hays), len(hays)


def router_of(panel) -> Router | None:
    """The app's router, or one over the MIDI adapter's (shared) table."""
    r = getattr(panel, "router", None)
    if r is None and panel.midi is not None:
        r = panel.router = Router(panel.reg, panel.midi.table)
    return r


def edit(panel, *commands: Command, label: str = "") -> dict | None:
    """`commands`, the table's verbs, landed at once as one undo step
    (`PanelClient.ask`): the first command's result, or None when refused
    (the refusal's words on the head) or with no client. A verb that asks
    (Replace / Keep, a pair's overlap) returns its result naming the
    question, and the modal draws it (`route_asked`)."""
    client = ui_client.of(panel)
    if client is None:
        return None
    reply = client.ask(*commands, label=label)
    if not reply.ok:
        _state(panel)["error"] = f"routing: {reply.refusal.words if reply.refusal else ''}"
        return None
    _state(panel)["error"] = ""
    return reply.results[0] if reply.results else {}


def drag(panel, key: str, command: Command, label: str = "", linger: float = 0.0) -> None:
    """`command`, a table verb, as this frame's write of drag `key` (a
    slider held, a field typed in): one undo step however long the drag
    runs, ending `linger` seconds after its last write with no button down."""
    client = ui_client.of(panel)
    if client is not None:
        client.drag(key, command, label=label, linger=linger)


def _route_args(b: Binding) -> dict:
    """How a verb names route `b`: its source and op (its id is its target)."""
    return {"source": b.source, "op": b.op}


def _row_args(b: Binding) -> dict:
    """How ``tune`` and ``move`` name route `b`: its source, op and whether
    it is enabled (a sleeping row may sit beside an awake one of its op)."""
    return {**_route_args(b), "enabled": bool(b.enabled)}


def add_route(panel, target: str, source: str | None = None, depth: float = LANE_DEPTH,
              op: str = "push") -> dict | None:
    """A new `push` row from the selected band's lane of the analyzer the desk
    controls (or `source`) to target, into the loaded patch (no file written),
    by ``route``: it rests where its source does and travels on the default
    feel (`motion.DEFAULT_ROUTE_FEEL`, the `smooth` spring). The verb's
    result; it names the question when the target already has a performer
    or the row would stand beside a pair's mapping (the modal is up, and
    *Replace* puts the row in). None when refused: no source and no
    analyzer, or the referee's words, said on the head."""
    args = {"depth": depth, "op": op, **({"source": source} if source else {})}
    return edit(panel, Command("route", target, args), label=f"route into {target}")


def asked(result: dict | None) -> bool:
    """Did the verb's `result` ask a question rather than land?"""
    return result is not None and "question" in result


# ---- the prompt: one performer per target, so a second one asks ----

def ask(panel, old: Binding, new: Binding, commit: Callable[[], object]) -> None:
    """Hold the question: `old` performs the target now, `new` asks for it,
    `commit` is what *Replace* does to the table (the loaded patch's
    routes; no file). Until it is answered the table is untouched. Every commit goes
    through `Bindings.replace_owner`, which reads the target's owner at
    that moment — `old` is who to name, not who to remove."""
    _state(panel)["prompt"] = (old, new, commit)


def ask_pair(panel, asked: PairAsk) -> None:
    """Hold the question a pair's overlap asks: nothing lands until
    `answer_pair`. A learn's is on the shared `Learn`, as `pending` is."""
    _state(panel)["pair"] = asked


def _clear_pair(panel) -> None:
    _state(panel)["pair"] = None
    lrn = getattr(panel, "learn", None)
    if lrn is not None:
        lrn.pair_ask = None


def say_pair(panel, words: str) -> None:
    """Where every page shows it, as a refusal from any page is."""
    lib, lrn = getattr(panel, "library", None), getattr(panel, "learn", None)
    if lib is not None and hasattr(lib, "say"):
        lib.say(words)
    if lrn is not None:
        lrn.said(words)


def pair_question_up(panel) -> PairAsk | None:
    """The overlap question up now, or None. One gone stale (`PairAsk.stale`) is
    withdrawn, and says so."""
    asked = _state(panel).get("pair") or getattr(getattr(panel, "learn", None), "pair_ask", None)
    if asked is None or not asked.stale:
        return asked
    _clear_pair(panel)
    say_pair(panel, withdrawn_words(asked))
    return None


def answer_pair(panel, choice: str) -> None:
    """`KEEP_BOTH`, `TAKE_OVER` or `CANCEL`, for the question up."""
    asked = pair_question_up(panel)
    if asked is not None:
        _clear_pair(panel)
        say_pair(panel, settle_pair(asked, choice, panel.reg))


def _move_source(panel, b: Binding, source: str) -> dict | None:
    """A row's source combo (``move``): onto a pair whose poles have rows, it asks."""
    return edit(panel, Command("move", b.target, {**_row_args(b), "to_source": source}),
                label=f"move {b.target}")


def _retarget(panel, b: Binding, picked: str) -> dict | None:
    """A row's target combo (``move``): onto a taken target, it asks Replace / Keep."""
    return edit(panel, Command("move", b.target, {**_row_args(b), "to_target": picked}),
                label=f"move {b.target}")


def _tune(panel, b: Binding, label: str, **cells) -> dict | None:
    """Route `b`'s cells set (``tune``), one undo step."""
    return edit(panel, Command("tune", b.target, {**_row_args(b), **cells}), label=label)


def _question(panel) -> tuple[Binding, Binding, Callable[[bool], object]] | None:
    """(old, new, settle) — the question up now and how to settle it:
    the page's own first (settle(True) commits), else a learn the referee
    refused (`panel.learn.pending`; settle is its `resolve_pending`).
    None when nothing asks."""
    st = _state(panel)
    held = st["prompt"]
    if held is not None:
        old, new, commit = held

        def settle(replace_it: bool) -> None:
            st["prompt"] = None
            if replace_it:
                commit()
        return old, new, settle
    lrn = panel.learn
    if lrn is not None and lrn.pending is not None:
        new, old = lrn.pending
        return old, new, lrn.resolve_pending
    return None


def prompt(panel) -> tuple[Binding, Binding] | None:
    """(old, new) of the question up now, or None."""
    q = _question(panel)
    return None if q is None else (q[0], q[1])


def answer(panel, replace_it: bool) -> None:
    """*Replace* (True) or *Keep* (False) for the question up: GRAPH's
    held one (`ask`), else a route's the engine asked (`route_asked`),
    else a held learn's (the engine's question once it has read it, else
    the Learn's own `resolve_pending`, whose step is its own). Replace
    changes the loaded patch's routes — no file is written."""
    choice = "replace" if replace_it else "keep"
    eq = route_asked(panel)
    if _state(panel)["prompt"] is None and eq is not None and eq["type"] == "replace":
        answer_route(panel, eq, choice)
        return
    q = _question(panel)
    if q is None:
        return
    lq = next((x for x in _client_questions(panel)
               if x.get("type") == "replace" and x.get("asker") is None), None)
    if _state(panel)["prompt"] is None and lq is not None:
        answer_question(panel, lq, choice)
        return
    if replace_it and _state(panel)["prompt"] is not None:
        undo.push(f"replace {q[0].target}")    # DEBT: graph-held-replace
    q[2](replace_it)


# ---- the conflict sheet — a spawn's question ----
#
# The engine's ``spawn`` question: a patch whose control rows collide with the
# loadable patch's, or whose devices the environment lists set up differently.
# Its `detail` says each conflict and device in words; the answers a person
# picks before pressing Spawn (index → "patch" / "preset", every row the
# patch's at first; a device by role, the environment's at first) are this
# panel's until it answers (`sides`). The same modal draws it, ahead of the
# Replace / Keep question, wider. While it is up the hands learn nothing
# (`Learn.hold`, kept in step every frame).

SHEET_W = 560.0
DEVICE_SHEET_TIP = ("Each device: which setup it has, the environment's or the group's. The "
                    "group's changes the entry in the device list")
SHEET_TIP = ("Each row: which keeps this control — the patch's row, or the one the loadable "
             "patch has. A row the loadable patch keeps is not added; the group says so")


def _sides(panel, q: dict) -> dict:
    """This panel's answers to spawn question `q` so far, by conflict index
    and device role: the ones the engine starts from until a row is picked."""
    held = _state(panel).setdefault("sides", {})
    got = held.get(q["id"])
    if got is None:
        start = (q.get("detail") or {}).get("sides", {})
        got = held[q["id"]] = {**{int(k): v for k, v in start.get("rows", {}).items()},
                               **start.get("devices", {})}
    return got


def device_differs(panel, landing) -> dict[str, tuple[dict, dict]]:
    """The sheet's device rows (`sheet`'s landing): each role the environment
    lists set up differently, (its setup here, the group's)."""
    return landing.differ


def sheet(panel):
    """(landing, choices) of the spawn's question open now, or None: the
    conflicts (`kind`, `control_or_source`) and the differing devices
    (`differ`) as the engine said them, and this panel's answers so far."""
    q = engine_question(panel, "spawn")
    if q is None:
        return None
    d = q.get("detail") or {}
    landing = SimpleNamespace(
        conflicts=[SimpleNamespace(kind=c["kind"], control_or_source=c["control"])
                   for c in d.get("conflicts", ())],
        differ={x["role"]: (x["here"], x["group"]) for x in d.get("devices", ())})
    return landing, _sides(panel, q)


def choose(panel, k: int, which: str) -> None:
    """Row `k` of the sheet answered: ``"patch"`` or ``"preset"``."""
    q = engine_question(panel, "spawn")
    if q is not None and 0 <= k < len((q.get("detail") or {}).get("conflicts", ())):
        _sides(panel, q)[k] = which


def choose_device(panel, role: str, which: str) -> None:
    """Device `role`'s row answered: ``"patch"`` (the group's setup) or
    ``"preset"`` (the environment's). The answers are keyed by role beside
    the conflicts' indexes."""
    q = engine_question(panel, "spawn")
    if q is not None and any(x["role"] == role for x in (q.get("detail") or {}).get("devices", ())):
        _sides(panel, q)[role] = which


def keep_all(panel, which: str = "preset") -> None:
    """**keep all existing** (every control row to the loadable patch) — or, with
    ``"patch"``, **take all** (every control row back to the patch). The device
    rows are not touched: each is answered on its own, since the group's
    setup changes the shared device list."""
    q = engine_question(panel, "spawn")
    if q is not None:
        sides = _sides(panel, q)
        for k in range(len((q.get("detail") or {}).get("conflicts", ()))):
            sides[k] = which


def settle_sheet(panel, go: bool):
    """**Spawn** (`go`: the whole landing with this panel's answers, one undo
    step) or **Cancel** (nothing lands, no undo step): the spawn's question
    answered. Returns the refusal of a spawn the engine would not land (said
    on the head; the question is then cancelled), else None."""
    q = engine_question(panel, "spawn")
    if q is None:
        return None
    if not go:
        answer_question(panel, q, "cancel")
        return None
    reply = answer_question(panel, q, "spawn", wire_sides(_sides(panel, q)))
    if reply is None or reply.ok:
        return None
    why = reply.refusal.words if reply.refusal is not None else ""
    then = _state(panel).setdefault("on_answer", {}).pop(q["id"], None)
    if then is not None:
        then("spawn", {"refused": why})
    answer_question(panel, q, "cancel")
    return why


# ---- the engine's questions, as the modal draws and answers them ----
#
# A question the engine holds (`surface.questions`) is read off the panel's
# client each frame (`PanelClient.questions`) and answered with ``answer``
# (`PanelClient.ask`: at once). What the panel does once its own question is
# answered (its words on the head) is kept by the question's id
# (`on_answer`) and run when it answers.


def engine_question(panel, kind: str) -> dict | None:
    """The engine's open question of `kind` first asked (`Question.to_json`), or
    None. A panel with no client yet has none open: reading makes it none."""
    client = panel.__dict__.get("client")
    if client is None:
        return None
    return next((q for q in client.questions() if q.get("type") == kind), None)


def answer_route(panel, q: dict, choice: str):
    """A route's question answered (`answer_question`), its words said where
    every page shows them (`say_pair`); the reply."""
    reply = answer_question(panel, q, choice)
    _state(panel).setdefault("answered", set()).add(q["id"])
    if reply is not None and reply.ok and reply.results:
        say_pair(panel, str(reply.results[0].get("said") or ""))
    return reply


def _client_questions(panel) -> list[dict]:
    client = panel.__dict__.get("client")
    return [] if client is None else client.questions()


def route_asked(panel) -> dict | None:
    """The engine's open question a table verb asked (a Replace / Keep or a
    pair's, `questions.route_question`), first asked, or None. A Learn's
    are its own: no client asked them."""
    return next((q for q in _client_questions(panel)
                 if q.get("type") in ("replace", "pair") and q.get("asker") is not None), None)


def on_answer(panel, qid: str, then: Callable[[str, dict], None]) -> None:
    """`then(choice, result)` once this panel answers question `qid`
    (`result`: the reply's, its `said` among it)."""
    _state(panel).setdefault("on_answer", {})[qid] = then


def answer_question(panel, q: dict, choice: str, sides: dict | None = None):
    """Answer engine question `q` with `choice` (and a spawn's `sides`), landed
    at once (``answer``); the reply, or None with no client. Answered, what
    this panel asked to do then (`on_answer`) runs with the reply's result.
    The hands may learn again."""
    lrn = getattr(panel, "learn", None)
    if lrn is not None and hasattr(lrn, "hold"):
        lrn.hold(False)
    client = ui_client.of(panel)
    if client is None:
        return None
    args = {"choice": choice, **({"sides": sides} if sides is not None else {})}
    reply = client.ask(Command("answer", q["id"], args))
    if reply.ok:
        then = _state(panel).setdefault("on_answer", {}).pop(q["id"], None)
        if then is not None:
            then(choice, reply.results[0] if reply.results else {})
    return reply


WITHDRAWN = "nothing landed: the table changed while {asks} asked"


def _forget_answers(panel, open_ids) -> None:
    """What to do on an answer this panel will never give, and the answers it
    was picking: its question closed. A route's question this panel drew
    and nobody answered was withdrawn (the table moved under it): said."""
    st = _state(panel)
    shown, answered = st.setdefault("shown", {}), st.setdefault("answered", set())
    for qid in [k for k in shown if k not in open_ids]:
        words = shown.pop(qid)
        if qid not in answered:
            say_pair(panel, WITHDRAWN.format(asks=words))
    st["answered"] &= set(shown)
    for key in ("on_answer", "sides"):
        held = _state(panel).get(key)
        if held:
            for qid in [k for k in held if k not in open_ids]:
                del held[qid]


# ---- the removal sheet — deleting devices from the shared list ----
#
# The engine's ``removal`` question: the roles to take out of the device list,
# each role's words and the routes that go dormant (its `detail`). The same
# modal draws it, at the Replace / Keep prompt's width, and holds the hands' learn.

REMOVAL_TIP = ("The device list is the rig's, shared by every patch and both Macs: the "
               "devices leave it for all of them, and no patch file is touched")
DORMANT_TIP = ("A row whose source is gone rests, and stays in the patch; it wakes when "
               "a device of the same role is listed again")


def removal_sheet(panel):
    """(removal, names) of the removal question open now, or None: `removal`'s
    `roles` and `dormant` as the engine counted them, `names` each role's words."""
    q = engine_question(panel, "removal")
    if q is None:
        return None
    d = q.get("detail") or {}
    return (SimpleNamespace(roles=tuple(d.get("roles", ())), dormant=int(d.get("dormant", 0))),
            dict(d.get("names", {})))


def settle_removal(panel, go: bool):
    """**Remove** (`go`) or **Cancel** (nothing changes): the removal question
    answered; the words said, or None with no question open."""
    q = engine_question(panel, "removal")
    if q is None:
        return None
    reply = answer_question(panel, q, "remove" if go else "cancel")
    if reply is None:
        return None
    if not reply.ok:
        return reply.refusal.words if reply.refusal is not None else ""
    return str(reply.results[0].get("said") or "") if reply.results else ""


def _removal_body(panel, q: dict) -> None:
    """The sheet's body: what leaves the list, the routes that rest, **Remove** /
    **Cancel**."""
    d = q.get("detail") or {}
    names = d.get("names", {})
    ui._micro("remove from the device list")
    imgui.text_wrapped(q["words"][0])
    if imgui.is_item_hovered():
        ui.tooltip(REMOVAL_TIP)
    imgui.indent()
    for role in d.get("roles", ()):
        imgui.text_wrapped(names.get(role, role))
    imgui.unindent()
    words = d.get("resting", "")
    if words:
        imgui.spacing()
        imgui.text_colored(ui.WARN, words)
        if imgui.is_item_hovered():
            ui.tooltip(DORMANT_TIP)
    imgui.spacing()
    if ui.chip("Remove##removal"):
        answer_question(panel, q, "remove")
        imgui.close_current_popup()
    if imgui.is_item_hovered():
        ui.tooltip(REMOVAL_TIP)
    imgui.same_line()
    if ui.chip("Cancel##removal"):
        answer_question(panel, q, "cancel")
        imgui.close_current_popup()
    if imgui.is_item_hovered():
        ui.tooltip("Remove nothing")


def _sheet(panel, q: dict) -> None:
    """The sheet's body (inside the modal): the title, a row per conflict —
    its words, then **the patch** / **the loadable patch**, lit as answered — then
    **keep all existing** and **take all**, the wants, **Spawn** / **Cancel**."""
    d = q.get("detail") or {}
    choices = _sides(panel, q)
    ui._micro("conflicts")
    imgui.text_wrapped(d.get("title", ""))
    if d.get("conflicts"):
        _control_rows(panel, d["conflicts"], choices)
    if d.get("devices"):
        _device_rows(d["devices"], panel, choices)
    wants = d.get("wants") or ()
    if wants:
        imgui.spacing()
        ui._micro("waits for")
        for line in wants:
            imgui.text_colored(ui.WARN, line)
    imgui.separator()
    if ui.chip("Spawn##sheet"):
        settle_sheet(panel, True)
        imgui.close_current_popup()
    if imgui.is_item_hovered():
        ui.tooltip("Land the patch with these answers — one undo step")
    imgui.same_line()
    if ui.chip("Cancel##sheet"):
        settle_sheet(panel, False)
        imgui.close_current_popup()
    if imgui.is_item_hovered():
        ui.tooltip("Land nothing")


def _control_rows(panel, conflicts, choices) -> None:
    """The sheet's two-way rows: a row per conflict, **keep all existing**
    and **take all**."""
    imgui.text_disabled(f"{len(conflicts)} control"
                        f"{'' if len(conflicts) == 1 else 's'} the loadable patch already "
                        "uses: which keeps each?")
    if imgui.is_item_hovered():
        ui.tooltip(SHEET_TIP)
    imgui.spacing()
    for k, c in enumerate(conflicts):
        imgui.text(f"{c['what']}:")
        imgui.same_line()
        if ui.lit_chip(f"the patch: {c['patch']}##sheet.{k}.patch", choices.get(k) != "preset"):
            choose(panel, k, "patch")
        imgui.same_line()
        if ui.lit_chip(f"the loadable patch: {c['loadable']}##sheet.{k}.preset",
                       choices.get(k) == "preset"):
            choose(panel, k, "preset")
    imgui.spacing()
    if ui.chip("keep all existing##sheet"):
        keep_all(panel, "preset")
    if imgui.is_item_hovered():
        ui.tooltip("Every row to the loadable patch: the patch's rows on those controls are not added")
    imgui.same_line()
    if ui.chip("take all##sheet"):
        keep_all(panel, "patch")
    if imgui.is_item_hovered():
        ui.tooltip("Every row back to the patch")


DEVICE_WORDS_MAX = 36           # characters of a device's fields a sheet chip shows; the tooltip has all


def device_words(setup: dict) -> str:
    """A device's differing fields as the sheet says them: "taps [[2, 1.0]]"."""
    return ", ".join(f"{k} {v}" for k, v in setup.items())


def _short(words: str) -> str:
    return words if len(words) <= DEVICE_WORDS_MAX else words[:DEVICE_WORDS_MAX - 1] + "…"


def _device_rows(devices, panel, choices) -> None:
    """The sheet's device rows: per role the environment lists set up
    differently, **the environment's** / **the group's**, lit as answered
    (the environment's at first: nothing listed is changed unasked)."""
    imgui.spacing()
    imgui.text_disabled(f"{len(devices)} device{'' if len(devices) == 1 else 's'} the "
                        "environment lists set up differently: which keeps each?")
    if imgui.is_item_hovered():
        ui.tooltip(DEVICE_SHEET_TIP)
    for x in devices:
        role, have, mine = x["role"], x["here"], x["group"]
        imgui.text(f"{role}:")
        imgui.indent()
        if ui.lit_chip(f"the environment's: {_short(device_words(have))}##sheet.{role}.env",
                       choices.get(role) != "patch"):
            choose_device(panel, role, "preset")
        if imgui.is_item_hovered():
            ui.tooltip(device_words(have))
        if ui.lit_chip(f"the group's: {_short(device_words(mine))}##sheet.{role}.group",
                       choices.get(role) == "patch"):
            choose_device(panel, role, "patch")
        if imgui.is_item_hovered():
            ui.tooltip(device_words(mine))
        imgui.unindent()


def modal(panel) -> None:
    """The Replace / Keep modal, drawn by the panel every frame — before
    anything else it draws, so a question shows on any page, with the
    panel hidden or collapsed; a learn can come from anywhere. A question
    withdrawn while the modal was up (a new learn armed) closes it. The
    engine's open questions are drawn here too: a spawn's conflict sheet
    first, in the same popup, wider (`SHEET_W`), then the device removal,
    then a route's Replace / Keep or pair overlap a client's ``route`` asked
    (`route_asked`); while any is up the shared `Learn` is held (`Learn.hold`: the hands learn
    nothing)."""
    st = _state(panel)
    sq = engine_question(panel, "spawn")
    lrn = getattr(panel, "learn", None)
    pair = pair_question_up(panel)
    rq = engine_question(panel, "removal")
    aq = route_asked(panel)
    client = panel.__dict__.get("client")
    _forget_answers(panel, {q["id"] for q in client.questions()} if client is not None else ())
    if lrn is not None and hasattr(lrn, "hold"):
        lrn.hold(sq is not None or pair is not None or rq is not None or aq is not None)
    q = _question(panel)
    st["modal"] = False                 # did the modal draw this frame (tests read it)
    st["sheet"] = False                 # …and was it the spawn's sheet
    st["removal"] = False               # …or the removal's
    if q is None and sq is None and pair is None and rq is None and aq is None:
        if imgui.is_popup_open(PROMPT):                  # stale: the question went away
            opened, _ = imgui.begin_popup_modal(PROMPT, None, imgui.WindowFlags_.no_title_bar)
            if opened:
                imgui.close_current_popup()
                imgui.end_popup()
        return
    if not imgui.is_popup_open(PROMPT):
        imgui.open_popup(PROMPT)
    vp = imgui.get_main_viewport()
    imgui.set_next_window_pos(vp.get_center(), imgui.Cond_.appearing, imgui.ImVec2(0.5, 0.5))
    imgui.set_next_window_size(imgui.ImVec2(SHEET_W if sq is not None else PROMPT_W, 0))
    opened, _ = imgui.begin_popup_modal(
        PROMPT, None, imgui.WindowFlags_.no_saved_settings | imgui.WindowFlags_.no_resize
        | imgui.WindowFlags_.no_title_bar)
    st["modal"] = opened
    if not opened:
        return
    if sq is not None:
        st["sheet"] = True
        _sheet(panel, sq)
        imgui.end_popup()
        return
    if pair is not None:
        _pair_body(panel, pair)
        imgui.end_popup()
        return
    if rq is not None:
        st["removal"] = True
        _removal_body(panel, rq)
        imgui.end_popup()
        return
    if aq is not None:
        st.setdefault("shown", {})[aq["id"]] = (aq.get("detail") or {}).get("asks") or aq["words"][-1]
        (_asked_pair_body if aq["type"] == "pair" else _asked_replace_body)(panel, aq)
        imgui.end_popup()
        return
    old, new, _ = q
    router = router_of(panel)           # a question exists only over a table: never None
    p = panel.reg.get(new.target)
    label = p.label if p is not None else new.target
    who, asks = router.describe(old), router.describe(new)
    ui._micro("one performer per parameter")
    imgui.text_wrapped(f"{label} is already performed by {who}.")
    imgui.text_disabled(f"{asks} asks for it.")
    imgui.spacing()
    if ui.chip("Replace"):
        answer(panel, True)
        imgui.close_current_popup()
    if imgui.is_item_hovered():
        ui.tooltip(f"{who} lets go; {asks}")
    imgui.same_line()
    if ui.chip("Keep"):
        answer(panel, False)
        imgui.close_current_popup()
    if imgui.is_item_hovered():
        ui.tooltip("Leave the table as it is")
    imgui.end_popup()


def _asked_replace_body(panel, q: dict) -> None:
    """A route's Replace / Keep, as the engine asked it: its words, then
    **Replace** / **Keep**, answered with ``answer``."""
    d = q.get("detail") or {}
    ui._micro("one performer per parameter")
    imgui.text_wrapped(q["words"][0])
    imgui.text_disabled(q["words"][1])
    imgui.spacing()
    if ui.chip("Replace##asked"):
        answer_route(panel, q, "replace")
        imgui.close_current_popup()
    if imgui.is_item_hovered():
        ui.tooltip(f"{d.get('performer', '')} lets go; {d.get('asks', '')}")
    imgui.same_line()
    if ui.chip("Keep##asked"):
        answer_route(panel, q, "keep")
        imgui.close_current_popup()
    if imgui.is_item_hovered():
        ui.tooltip("Leave the table as it is")


def _asked_pair_body(panel, q: dict) -> None:
    """A route's pair overlap, as the engine asked it: its words, then
    **Keep both**, **Let the pair take over**, **Cancel**, answered with ``answer``."""
    d = q.get("detail") or {}
    ui._micro("part of this pair is already mapped")
    for line in q["words"]:
        imgui.text_wrapped(line)
    if d.get("lets_go"):
        imgui.text_disabled(f"{d['lets_go']} lets go of {d.get('target', '')} either way.")
    imgui.spacing()
    for choice, chip, tip in (
            (KEEP_BOTH, "Keep both", "Both act: a press moves what it moved, and the pair too"),
            (TAKE_OVER, "Let the pair take over", "The rows above go, and the pair lands."
             + (f" A meta controller's row goes for every patch: {META_UNDO}"
                if d.get("meta") else "")),
            (CANCEL, "Cancel", "Land nothing")):
        if ui.chip(f"{chip}##asked"):
            answer_route(panel, q, choice)
            imgui.close_current_popup()
        if imgui.is_item_hovered():
            ui.tooltip(tip)


def _pair_body(panel, asked: PairAsk) -> None:
    """The overlap question: which control is mapped and to what, then
    **Keep both**, **Let the pair take over**, **Cancel**. No default: the chips
    take the mouse, and the panel has no keyboard navigation."""
    ui._micro("part of this pair is already mapped")
    for line in pair_lines(asked, panel.reg):
        imgui.text_wrapped(line)
    cur = asked.table.owner(asked.new.target)
    if asked.new.is_performer and cur is not None and not any(cur is x for x in asked.skip):
        imgui.text_disabled(f"{cur.describe()} lets go of {asked.new.target} either way.")
    imgui.spacing()
    if ui.chip("Keep both##pair"):
        answer_pair(panel, KEEP_BOTH)
        imgui.close_current_popup()
    if imgui.is_item_hovered():
        ui.tooltip("Both act: a press moves what it moved, and the pair too")
    if ui.chip("Let the pair take over##pair"):
        answer_pair(panel, TAKE_OVER)
        imgui.close_current_popup()
    if imgui.is_item_hovered():
        meta = any(is_meta_row(x) for x in asked.rows)
        ui.tooltip("The rows above go, and the pair lands."
                   + (f" A meta controller's row goes for every patch: {META_UNDO}" if meta else ""))
    if ui.chip("Cancel##pair"):
        answer_pair(panel, CANCEL)
        imgui.close_current_popup()
    if imgui.is_item_hovered():
        ui.tooltip("Land nothing")


META_LINE = "the meta controller's: tuned before the show"
PER_DECK_LINE = "the meta controller's: one per deck, a person's own"


def ctx_item(panel, p: Param) -> None:
    """The context menu's line: route the selected band's lane to this param."""
    real = panel._real(p)
    if router_of(panel) is None:
        return
    why = meta_refusal(real.id)
    if why is not None:                 # the refusal, in words
        imgui.text_disabled(META_LINE if is_shared_meta_id(real.id) else PER_DECK_LINE)
        if imgui.is_item_hovered():
            ui.tooltip(why)
        return
    if not real.modulatable:
        imgui.text_disabled("not modulatable")
        return
    if imgui.menu_item_simple("Route a lane here…"):
        got = add_route(panel, real.id)
        if got is not None and not asked(got):     # GRAPH selects it, its row in the pane
            _state(panel)["reveal"] = router_of(panel).table.owner(real.id)


# ---- the rows ----

def source_schemes(router: Router) -> list[str]:
    """The continuous schemes the combo offers, in order (no fixed list
    here): the router's — the device registry's `continuous_schemes`, `lfo`
    then each listed device's feeds — then any other scheme a performer row
    names, so a loadable patch's row on a device this environment lacks
    still shows its source."""
    out = list(router.schemes())
    for b in router.table.routes():
        # its Router key, qualifier and all (``axis@p2``)
        if b.head not in out:
            out.append(b.head)
    return out


def _sources(panel, router: Router) -> list[tuple[str, str]]:
    """(source, label) the combo offers: each analyzer's lanes first, by its
    name and the band's (the names the audio engine publishes each frame,
    `AudioEngine.publish`), then each continuous scheme the registry lists
    (`source_schemes`) that
    is around — its device has published labels, it is being fed this
    frame, or a row names it — one
    entry per lane, labelled as the adapter says ("lfo LFO 1") or by
    index, and addressed by name where the adapter publishes names
    (`Router.address`: ``hand:right.roll``).
    Nothing here knows what a scheme is: the bridge publishes its ext
    lanes' labels like any device, and a scheme no device
    publishes offers the lanes its rows name."""
    labels = getattr(router, "labels", {})
    out: list[tuple[str, str]] = []
    schemes = source_schemes(router)
    # each analyzer device's lanes, by the analyzer's name (`analyzer_words`);
    # one whose name another shares is told apart by its id, and one this
    # environment does not list offers the lanes its rows name, by number.
    # Until the engine has published (a panel with no frame loop behind it)
    # a listed analyzer's names are its own, so the combo always offers them
    analyzers = [sc for sc in schemes if base_scheme(sc) == "lane"]
    words = {sc: analyzer_words(panel, sc) for sc in analyzers}
    for scheme in analyzers:
        ident = scheme.partition(QUALIFIER)[2]
        who = words[scheme]
        if who != ident and list(words.values()).count(who) > 1:
            who = f"{who} ({ident})"
        names = list(labels.get(scheme) or _band_names(panel, ident))
        named = [b.index + 1 for b in router.table.bindings if b.head == scheme]
        n = len(names) or max(named, default=0)
        out += [(f"{scheme}:{i}", f"{who} {names[i] if i < len(names) else i}")
                for i in range(n)]
    for scheme in schemes:
        if scheme in analyzers:
            continue
        names = labels.get(scheme) or []
        vec = router.feeds.get(scheme)
        used = any(b.head == scheme for b in router.table.bindings)
        if not (names or vec is not None or used):
            continue
        named = [b.index + 1 for b in router.table.bindings if b.head == scheme]
        n = len(names) or (len(vec) if vec is not None else 0) or max(named, default=0)
        # a lane published with an empty label is no lane (the `mod`
        # scheme's index 0 and a removed modifier's place)
        out += [(router.address(scheme, i), f"{scheme} {names[i] if i < len(names) else i}")
                for i in range(n) if not (i < len(names) and names[i] == "")]
    return out


def _band_names(panel, ident: str) -> list[str]:
    """Listed analyzer `ident`'s band names, none for one not listed."""
    find = getattr(getattr(panel, "audio", None), "analyzer", None)
    lst = find(ident) if find is not None else None
    return list(lst.chain.band_names) if lst is not None else []


def analyzer_words(panel, scheme: str) -> str:
    """An analyzer device's lane scheme (``lane@scar-1``) as a person calls it:
    the analyzer's name (``kick``), else its id; its id while the engine does
    not list it."""
    ident = scheme.partition(QUALIFIER)[2]
    lst = getattr(getattr(panel, "audio", None), "analyzer", lambda _i: None)(ident)
    return lst.label if lst is not None else ident


def _gates(router: Router) -> list[tuple[str, str]]:
    """(address, label) for every switch an adapter offers as a gate — by
    name where the adapter publishes names (``hand:right.pinch.index``)."""
    return [(router.address(scheme, i), lb)
            for scheme, lanes in getattr(router, "gates", {}).items()
            for i, lb in lanes]


def _at(router: Router, addrs, addr: str | None) -> int:
    """Where `addr` is among `addrs`: the same string, else the same lane
    (a numeric ``hand:7`` from an older loadable patch is the entry that names its
    lane ``hand:right.y``); −1 when none."""
    if addr in addrs:
        return addrs.index(addr)
    if addr is None:
        return -1
    lane = router.lane(addr)
    if lane[1] < 0:
        return -1
    return next((k for k, a in enumerate(addrs) if a is not None and router.lane(a) == lane), -1)


def _gate_combo(panel, router: Router, b: Binding, gates: list[tuple[str, str]],
                width: float) -> None:
    """Which switch has to be held for this row to act, or none; a pick
    writes the switch's address (its name, where it has one)."""
    labels = ["no gate"] + [lb for _, lb in gates]
    addrs: list[str | None] = [None] + [a for a, _ in gates]
    cur = _at(router, addrs, b.when)
    if cur < 0:                        # a gate no adapter is offering now
        labels, addrs = labels + [b.when], addrs + [b.when]
        cur = len(addrs) - 1
    imgui.set_next_item_width(width)
    if imgui.begin_combo("##gate", labels[cur], imgui.ComboFlags_.no_arrow_button):
        for i, lb in enumerate(labels):
            sel, _ = imgui.selectable(lb, i == cur)
            if sel:
                when = {} if addrs[i] is None else {"when": addrs[i]}
                edit(panel, Command("gate", b.target, {**_route_args(b), **when}),
                     label=f"gate {b.target}")
        imgui.end_combo()
    if imgui.is_item_hovered():
        ui.tooltip("A switch (a pinch, a pad button) that must be held for this route to act — "
                          "the same movement can then mean two things")


def _live(panel, router: Router, b: Binding) -> float | None:
    """The source's normalized reading this frame, None while it isn't live."""
    return reading(panel, router, b.source)


def reading(panel, router: Router, source: str) -> float | None:
    """A source address's normalized reading this frame (a row's source, a
    modifier's input), None while it isn't live."""
    if not source:
        return None
    scheme, i = router.lane(source)        # a number, or a name (`Router.names`)
    vec = router.feeds.get(scheme)
    if vec is None or not 0 <= i < len(vec):
        return None
    u = float(vec[i])
    return None if math.isnan(u) else u     # NaN: a hand out of view


def route_target(p: Param) -> bool:
    """Can a route land on this param? Modulatable, which no meta param is
    One rule for the target combo, the menu's Learn
    items and Route from ▸ (`ui_graph.route_from_items`)."""
    return p.modulatable


def undriven_words(p: Param) -> str:
    """Why a row standing on `p`, which no lane may drive, does nothing: the
    rule's words on a meta param, as `ctx_item` says it."""
    return f"{meta_refusal(p.id) or f'{p.id} is not modulatable'} — the row is dormant"


def _targets(panel) -> list[Param]:
    return [p for p in panel.reg if route_target(p) and not p.alias]


def _scales(panel, target: str | None = None) -> list[Param]:
    """What a row's scale may be: a continuous **meta controller** param
    (an analyzer's drive, `band.<id>.gain`, on the rate routes) — a
    macro scales a route as a depth subscriber, shown on the
    row as a chip, and a patch param is no attenuator a loadable patch could
    carry — less the row's own target: a row scaled by what it pushes
    strobes (the push grows the scale grows the push, then clamps and lets
    go, every frame)."""
    reg = panel.reg
    return [q for q in reg if q.kind is Kind.CONTINUOUS and not q.alias
            and part_of(q) == "shared_meta" and q.id != target]


def _depth_chips(router: Router, b: Binding) -> list[str]:
    """"× macro.N" for each macro whose depth subscriber names this route."""
    return [f"× {mid}" for mid, _ in router.table.depth_subs(b)]


def _param_combo(panel, label: str, current: str | None, width: float,
                 candidates, none: str | None = None) -> str | None | bool:
    """A searchable combo over params, grouped: returns the id picked, None
    for the `none` entry, or False when nothing changed. `candidates` is a
    list of params or a thunk for one — called only while the combo is
    open, so a closed row never walks the registry."""
    st = _state(panel)
    imgui.set_next_item_width(width)
    shown = current if current is not None else (none or "—")
    if not imgui.begin_combo(label, shown):
        return False
    if callable(candidates):
        candidates = candidates()
    picked: str | None | bool = False
    if imgui.is_window_appearing():
        st["filter"] = ""
        imgui.set_keyboard_focus_here()
    imgui.set_next_item_width(-1)
    _, st["filter"] = ui.input_text_with_hint("##find", "find", st["filter"])
    needle = st["filter"].lower()
    if none is not None:
        sel, _ = imgui.selectable(none, current is None)
        if sel:
            picked = None
    group = None
    for p in candidates:
        if needle and needle not in p.id.lower() and needle not in p.label.lower():
            continue
        if p.group != group:
            group = p.group
            ui._micro(group_word(group) or "misc")
        sel, _ = imgui.selectable(f"{p.id}##{p.id}", p.id == current)
        if imgui.is_item_hovered() and p.tip:
            ui.tooltip(p.tip)
        if sel:
            picked = p.id
    imgui.end_combo()
    return picked


# why an enabled row acts on nothing on the deck the panel shows: its param does
# not land on this deck, or its controller is on the other deck
DORMANT_OFF_AIR = "dormant off air: lands when this deck is on air"
DORMANT_AWAY = "dormant: its controller is on the other deck"


def dormant_words(reg, router: Router, b: Binding, p: Param | None) -> str | None:
    """The line under a row that is dormant because of which `Deck` this is, or None. A
    deck off air's other rows act: they build the look there, out of the room's sight.
    Not for a row switched off or with no target, which say so already."""
    if p is None or not b.enabled:
        return None
    if not reg.lands(p):
        return DORMANT_OFF_AIR
    # `lane`: as the pass reads it, a source qualified with the primary's own role is bare
    return DORMANT_AWAY if router.lane(b.source)[0] in router.sources.away_from(router) else None


def desk_elsewhere(panel, table) -> str | None:
    """While the APC40 is on another `Deck` than the panel: the words that say so.
    What a person sees of the desk is the panel's deck's rows, and those and the hardware
    then disagree on purpose. None with no meta controller, or no such desk connected: one
    listed and unplugged plays nothing, though its pointer stands."""
    meta = getattr(panel, "meta", None)
    regs = getattr(panel, "devices", None)
    if meta is None or table is None or regs is None:
        return None
    role = table.primary_role()
    p, desk = meta.pointers.get(role), regs.get(role)
    if p is None or desk is None or desk.status != "connected" or p.deck is meta.panel:
        return None
    return f"the desk plays {meta.deck_name(p.deck)}"


def _row(panel, router: Router, b: Binding, k: int) -> bool:
    """One route, two lines; returns True when the row asked to be deleted.
    The source combo's list is the one `page` built for this draw (the
    state's "sources"), else built here."""
    reg, st = panel.reg, _state(panel)
    imgui.push_id(k)
    p = reg.get(b.target)
    # line 1: on · source · target · op · ×
    changed, on = ui.checkbox("##on", b.enabled)
    if changed:                             # waking a row onto a taken target asks
        edit(panel, Command("enable", b.target, {**_route_args(b), "on": on}),
             label=f"{'wake' if on else 'sleep'} {b.target}")
    if imgui.is_item_hovered():
        ui.tooltip("Enabled — a dormant row keeps its settings and owns nothing")
    imgui.same_line()
    sources = st.get("sources") or _sources(panel, router)
    labels = [lb for _, lb in sources]
    cur = _at(router, [s for s, _ in sources], b.source)
    imgui.set_next_item_width(SRC_W)
    if cur < 0:
        labels, cur = labels + [b.source], len(labels)
    if imgui.begin_combo("##src", labels[cur], imgui.ComboFlags_.no_arrow_button):
        for i, lb in enumerate(labels):
            sel, _ = imgui.selectable(lb, i == cur)
            if sel and i < len(sources):
                # its subscribers too
                _move_source(panel, b, sources[i][0])
        imgui.end_combo()
    imgui.same_line()
    sp = imgui.get_style().item_spacing.x
    op_w = ui.chip_w("push")
    feel_w = ui.chip_w("spring")
    picked = _param_combo(panel, "##target", b.target,
                          -(feel_w + op_w + ui.chip_w("×") + 3 * sp),
                          lambda: _targets(panel))
    if picked:                              # onto a taken target: the referee asks
        _retarget(panel, b, picked)
    if p is None:
        if imgui.is_item_hovered():
            ui.tooltip(f"{b.target}: no such param — the row is dormant")
    elif not p.modulatable and imgui.is_item_hovered():
        ui.tooltip(undriven_words(p))
    imgui.same_line()
    if b.op == TURN_OP:                     # a turn reads no feel: nothing to pick
        imgui.dummy(imgui.ImVec2(feel_w, 0))
    else:
        _feel_chip(panel, router, b, feel_w)
    imgui.same_line()
    label = OP_CHIP.get(b.op, "push")
    if ui.lit_chip(f"{label}##op", b.op != "push", ui.DIM, imgui.ImVec2(op_w, 0)):
        _tune(panel, b, f"op {b.target}", to_op=_next_op(b, p is not None and p.wrap))
    if imgui.is_item_hovered():
        ui.tooltip("push: depth × (source − rest) added to the base\n"
                          "pos:  depth × source is the position across the whole\n"
                          "      control, along its curve, while the source is live\n"
                          "turn: the source's change is added to the base and stays;\n"
                          "      shut the gate, move freely, open it: no jump\n"
                          "click to switch")
    ui.flush_right(ui.chip_w("×"))
    imgui.push_style_color(imgui.Col_.text, ui.DIM)
    kill = ui.chip("×")
    imgui.pop_style_color()
    if imgui.is_item_hovered():
        ui.tooltip("Delete this route")
    # line 2: depth · rest · scale · live
    imgui.dummy(imgui.ImVec2(18, 0))
    imgui.same_line()
    changed, v = panel._raw_slider(
        "depth", b.value, -DEPTH_MOD, DEPTH_MOD, "%+.2f",
        "Depth, signed" + DEPTH_TIP.get(b.op, DEPTH_TIP["push"]) + "\nctrl-click to type",
        DEPTH_W)
    if changed:
        drag(panel, f"depth.{b.source}.{b.target}",
             Command("tune", b.target, {**_row_args(b), "depth": v}), f"depth {b.target}")
    imgui.same_line()
    if b.op == "push":
        auto = b.rest is None
        rest = router.rest_of(b.source) if auto else float(b.rest)
        changed, v = panel._raw_slider(             # the source's own: shown, dimmed
            "rest", rest, 0.0, 1.0, "%.2f",
            "Rest — the source reading that pushes nothing"
            + (" (the source's own)" if auto else " (this row's own)")
            + "\ndrag to set the row's own; ctrl-click to type", REST_W, dim=auto)
        if changed:                                 # dragged: the row's own number
            drag(panel, f"rest.{b.source}.{b.target}",
                 Command("tune", b.target, {**_row_args(b), "rest": v}), f"rest {b.target}")
        imgui.same_line()
        if not auto:
            imgui.push_style_color(imgui.Col_.text, ui.DIM)
            if ui.chip(AUTO):
                _tune(panel, b, f"rest {b.target}", rest=None)
            imgui.pop_style_color()
            if imgui.is_item_hovered():
                ui.tooltip("Back to the source's own rest")
            imgui.same_line()
    gates = _gates(router)
    gate_w = GATE_W if gates else 0.0
    for chip in _depth_chips(router, b):          # read-only: the macro's subscriber
        imgui.text_colored(ui.DIM, chip)
        if imgui.is_item_hovered():
            ui.tooltip("A macro's depth subscriber scales this route"
                              "; edited with the macro, not here")
        imgui.same_line()
    scale = _param_combo(panel, "##scale", b.scale,
                         -(BAR_W + gate_w + sp * (2 if gate_w else 1)),
                         lambda: _scales(panel, b.target), none="× 1")
    if scale is not False:
        _tune(panel, b, f"scale {b.target}", scale=scale)
    if imgui.is_item_hovered():
        ui.tooltip("A meta controller param whose live value multiplies the depth — "
                          "an analyzer's drive on the rate routes. Never the "
                          "row's own target, never a performance param: a macro scales "
                          "a route through its depth subscriber.")
    if gates:
        imgui.same_line()
        _gate_combo(panel, router, b, gates, gate_w)
    imgui.same_line()
    _live_bar(panel, router, b, p)
    dormant = dormant_words(reg, router, b, p)
    if dormant is not None:
        imgui.dummy(imgui.ImVec2(18, 0))
        imgui.same_line()
        imgui.text_colored(ui.DIM, dormant)
    if b.motion is not None and b.motion.on:      # lines 3–4: the row's own feel
        _feel_line(panel, router, b)
    imgui.pop_id()
    return kill


def next_feel(m: Motion | None) -> Motion | None:
    """The feel chip's next step along FEEL_CYCLE, keeping follow's knobs;
    the step onto spring lands on the default route feel's knobs (the
    `smooth` spring, `motion.DEFAULT_ROUTE_FEEL`), the spring a new route
    is made with, not the dataclass's bouncier default."""
    mode = None if m is None else m.mode
    i = FEEL_CYCLE.index(mode) if mode in FEEL_CYCLE else -1
    nxt = FEEL_CYCLE[(i + 1) % len(FEEL_CYCLE)]
    if nxt is None:
        return None
    m = Motion(nxt) if m is None else replace(m, mode=nxt)
    if nxt == "spring":
        m = replace(m, dur=motion.DEFAULT_ROUTE_FEEL.dur, bounce=motion.DEFAULT_ROUTE_FEEL.bounce)
    return m


def _feel(m: Motion | None) -> dict | None:
    """A feel as ``tune`` takes it."""
    return None if m is None else m.to_json()


def _feel_chip(panel, router: Router, b: Binding, width: float) -> None:
    """The row's feel, as a chip that cycles FEEL_CYCLE: lit while the row
    has a feel of its own, dim on auto (the source's) and still."""
    mode = None if b.motion is None else b.motion.mode
    if ui.lit_chip(f"{FEEL_CHIP.get(mode, 'auto')}##feel", mode in ("follow", "spring"),
                   ui.DIM, imgui.ImVec2(width, 0)):
        _tune(panel, b, f"feel {b.target}", feel=_feel(next_feel(b.motion)))
    if imgui.is_item_hovered():
        src = router.source_feel(b.scheme)
        auto = ("the source's own: " + (src.describe() if src.on else "none")
                + (" (the pad's own feel)" if b.scheme == "axis" else ""))
        now = (auto if b.motion is None else
               "still: the reading as it comes" if not b.motion.on else b.motion.describe())
        ui.tooltip("Feel: how the reading travels before it acts\n"
                          "follow  the analyzer's envelope: attack away from rest,\n"
                          "        release back toward it, so a stick let go glides home\n"
                          "spring  a damped spring toward the reading: bounce 0 lands,\n"
                          "        above it overshoots and rings, below it creeps\n"
                          f"now: {now}\n"
                          "click to cycle auto, follow, spring, still")


def _feel_line(panel, router: Router, b: Binding) -> None:
    """The row's own feel: its knobs — attack / release, or a spring's
    loadable patch, perceptual duration and bounce — then, a line of its own the
    row's width, its shape and the feel working live beside it (ui_feel)."""
    m = b.motion
    sp = imgui.get_style().item_spacing.x
    imgui.dummy(imgui.ImVec2(18, 0))
    imgui.same_line()
    avail = imgui.get_content_region_avail().x
    if m.mode == "follow":
        knobs = (("atk", 0.0, motion.ATK_MAX, 1000.0, "atk %.0f ms", False,
                  "Attack: how long it takes to go 63 % of the way away from rest"),
                 ("rel", 0.0, motion.REL_MAX, 1000.0, "rel %.0f ms", False,
                  "Release: how long it takes to go 63 % of the way back toward rest"))
        knob_w = min(FEEL_W, (avail - sp) / 2)
    else:
        knobs = (("dur", motion.DUR_MIN, motion.DUR_MAX, 1000.0, "%.0f ms", True,
                  ("Perceptual duration: how long a move feels — short is tight, "
                   "long is lazy")),
                 ("bounce", motion.BOUNCE_MIN, motion.BOUNCE_MAX, 100.0, "bounce %.0f %%",
                  False, ("Bounce: 0 arrives fastest with no overshoot,\n"
                          "above 0 overshoots and rings, below 0 creeps")))
        spring_w = min(SPRING_W, avail * 0.3)
        knob_w = min(FEEL_W, (avail - spring_w - 2 * sp) / 2)
        picked = ui_feel.spring_picker("##spring", m, spring_w)
        if picked is not None:
            dur, bounce = motion.SPRINGS[picked]
            m = replace(m, dur=dur, bounce=bounce)
            _tune(panel, b, f"feel {b.target}", feel=_feel(m))
        if imgui.is_item_hovered():
            ui.tooltip("A named spring, each drawn as its curve — sets the duration and "
                       "bounce beside it; custom once either is moved off one")
        imgui.same_line()
    for j, (k, lo, hi, unit, fmt, log, tip) in enumerate(knobs):
        if j:
            imgui.same_line()
        changed, v = panel._raw_slider(k, float(getattr(m, k)) * unit, lo * unit, hi * unit, fmt,
                                       tip + "\nctrl-click to type", knob_w, log)
        if changed:
            m = replace(m, **{k: min(max(v / unit, lo), hi)})
            drag(panel, f"feel.{k}.{b.source}.{b.target}",
                 Command("tune", b.target, {**_row_args(b), "feel": _feel(m)}),
                 f"feel {b.target}")
    imgui.dummy(imgui.ImVec2(18, 0))
    imgui.same_line()
    trace = ui_feel.sample(panel, ("route", b.source, b.target),
                           _live(panel, router, b) if b.enabled else None, router.felt_now(b))
    ui_feel.draw(m, trace, imgui.get_content_region_avail().x, FEEL_PLOT_H)


def _live_bar(panel, router: Router, b: Binding, p: Param | None) -> None:
    """Source reading (white fill) and target effective norm (red hairline)."""
    u = _live(panel, router, b) if b.enabled else None
    h = imgui.get_frame_height()
    pos = imgui.get_cursor_screen_pos()
    dl = imgui.get_window_draw_list()
    bar_w = max(min(BAR_W, imgui.get_content_region_avail().x), 12.0)   # narrow: what is left
    x0, y0, x1, y1 = pos.x, pos.y + 3, pos.x + bar_w, pos.y + h - 3
    dl.add_rect(imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1),
                ui.u32(ui.LINE), 4.0)
    if u is not None:
        w = (x1 - x0 - 2) * min(max(u, 0.0), 1.0)
        dl.add_rect_filled(imgui.ImVec2(x0 + 1, y0 + 1), imgui.ImVec2(x0 + 1 + w, y1 - 1),
                           ui.u32(imgui.ImVec4(0.92, 0.92, 0.92, 0.85)), 3.0)
    if p is not None and p.modulated:
        x = x0 + 1 + (x1 - x0 - 2) * p.eff_norm
        dl.add_line(imgui.ImVec2(x, y0), imgui.ImVec2(x, y1), ui.u32(ui.RED), 2.0)
        panel.ghosts += 1
    imgui.dummy(imgui.ImVec2(bar_w, h))
    if imgui.is_item_hovered():
        src = "not live" if u is None else f"{u:.2f}"
        tgt = "—" if p is None else (f"{p.text()} → {panel._eff_text(p)}" if p.modulated
                                     else p.text())
        ui.tooltip(f"source {src}  ·  target {tgt}")


# ---- the head: the loaded patch, the layer, the last learn, the load's notes ----

def _loaded_patch(panel):
    """The library's `LoadedPatch` (loadable.py), or None on a panel without one."""
    lib = panel.library
    if lib is None or lib.reg is None or LOADABLE not in lib.kinds:
        return None
    return getattr(lib, "loaded_patch", None)


def _save_as(panel, name: str) -> None:
    ui_loadable._guard(panel, panel.library.save_as, LOADABLE, name)
    ui_loadable.invalidate(panel, LOADABLE)


def head(panel, router: Router) -> None:
    """The loaded patch · its dirty dot · the layer up · save · as; then
    the last learn and the last load's notes. The preset strip's own
    save / as (ui_loadable), over the same loadable patch — a factory one gets a
    user shadow (`Library.overwrite`)."""
    lib, table, st = panel.library, router.table, _state(panel)
    pr = _loaded_patch(panel)
    imgui.push_id("head")
    if pr is None or not ui_loadable._name_field(panel, NAMING, lambda n: _save_as(panel, n)):
        _loadable_line(panel, pr, table)
    imgui.pop_id()
    _learn_line(panel)
    if st["error"]:
        imgui.text_colored(ui.WARN, st["error"])
    if lib is not None and lib.error and LOADABLE in lib.error:
        imgui.text_colored(ui.WARN, lib.error)          # a loadable patch that would not load
    # the desk rows the last load dropped (an invariant control), on
    # one line so a file full of them never pushes the page off the window
    notes = getattr(pr, "desk_notes", None) or []    # (a Loadable patches from before a hot reload)
    if notes:
        more = f"  (+{len(notes) - 1} more)" if len(notes) > 1 else ""
        imgui.text_colored(ui.WARN, f"desk: {notes[0]}{more}")
        if len(notes) > 1 and imgui.is_item_hovered():
            ui.tooltip("\n".join(notes))
    # what the referee refused from the last loadable patch (one owner per target)
    # and what a migration dropped or moved, until the next edit
    for b, why in table.dropped:
        imgui.text_colored(ui.WARN, f"dropped {b.source} → {b.target}: {why}")
    for note in table.notes:
        imgui.text_disabled(note)
    # a loop no delay breaks: the cable the patch keeps off, while it stands
    for note in getattr(router, "modgraph_notes", ()):
        imgui.text_colored(ui.WARN, note)


def _loadable_line(panel, pr, table) -> None:
    lib = panel.library
    cur = pr.current if pr is not None else None
    ui._micro("patch")
    imgui.same_line()
    imgui.text(cur or ("—" if pr is not None else "no patch library"))
    if imgui.is_item_hovered():
        ui.tooltip("The loaded patch: its desk and its macros are this section, "
                          "its routes are on the canvas. A learn or an edit here changes it — the dot — "
                          "and writes nothing until save" if cur else "no patch loaded")
    edited = pr is not None and cur is not None and ui_loadable.dirty(panel, LOADABLE)
    rects = ui_loadable._state(panel)["rects"]
    rects.pop("head.dot", None)
    if edited:
        imgui.same_line(0, 4)
        rects["head.dot"] = ui.dirty_dot("edited since it loaded — save writes it")
    glob = table.layer == "global"
    layer = f"desk layer: {'global' if glob else 'patch'}"
    word = ui_loadable.save_label(lib, LOADABLE) if lib is not None else "save"
    sp = imgui.get_style().item_spacing.x
    # flush right; in a narrow pane on a row of its own
    right = ui.chip_w(word, "as") + ui._micro_width(layer) + sp
    avail = imgui.get_content_region_avail().x
    if imgui.get_item_rect_max().x + sp + right <= imgui.get_cursor_screen_pos().x + avail:
        imgui.same_line(avail - right)
    ui._micro(layer, ui.RED if glob else ui.DIM)
    if imgui.is_item_hovered():
        ui.tooltip("The desk's layer — SHIFT latches it (desk.shift). Global: "
                          "the meta controller's controls, never learned (a learn is refused); "
                          "patch: the loaded patch's desk. A patch load drops to it.")
    ui.beside(ui.chip_w(word, "as"))
    # the preset strip's own save chip,
    # lit while there is something to save
    if lib is None:
        imgui.begin_disabled()
        ui.chip(word)
        imgui.end_disabled()
    elif ui_loadable.save_chip(panel, LOADABLE, word, edited, key="head"):
        ui_loadable._guard(panel, lib.overwrite, LOADABLE)
        ui_loadable.invalidate(panel, LOADABLE)
    imgui.same_line()
    imgui.begin_disabled(pr is None)
    if ui.chip("as"):
        ui_loadable._begin_naming(panel, NAMING, cur or "")
    imgui.end_disabled()
    if imgui.is_item_hovered():
        ui.tooltip("Save the live state as a new user patch")


def _learn_line(panel) -> None:
    """What the armed learn waits for, or what the last one did — a
    refusal (the global layer, an invariant control) in the warning colour."""
    lrn = panel.learn
    if lrn is None:
        return
    refused = getattr(lrn, "refused", False)
    if lrn.learning and not (refused and lrn.last):
        imgui.text_colored(ui.RED, f"learning {lrn.learning} — {panel._learn_hint()}")
    elif lrn.last:
        # a refusal leaves the learn armed: the reason, and that it still waits
        still = f" — still learning {lrn.learning}" if lrn.learning and refused else ""
        imgui.push_style_color(imgui.Col_.text, ui.WARN if refused else ui.FAINT)
        imgui.text_wrapped(f"learn: {lrn.last}{still}")
        imgui.pop_style_color()


# ---- the desk: the loaded patch's layer ----

def control_name(table, b: Binding) -> str:
    """The control a MIDI row names, in Akai's words where the table's
    profile has them ("track knob 3"), else the row's own ("MIDI CC 48 ch1")."""
    name = apc40.control_name(b.source) if table.profile == "apc40" else None
    return name or b.describe()


def control_glyph(table, b: Binding) -> str:
    """What a desk or meta row prints first: the control's glyph on the
    on-screen desk ("D3"), else the row's own name."""
    g = apc40.glyph(b.source) if table.profile == "apc40" else None
    return g or b.describe()


def _control_cell(table, b: Binding, color=None) -> None:
    """The glyph, and Akai's name and the row's source on hover."""
    if color is None:
        imgui.text(control_glyph(table, b))
    else:
        imgui.text_colored(color, control_glyph(table, b))
    if imgui.is_item_hovered():
        ui.tooltip(f"{control_name(table, b)}  ·  {b.describe()}")


def _next_op(b: Binding, wraps: bool) -> str:
    """What the op chip's click makes of a row: a whole-circle lane on a
    wrapping target goes between position and turn, as `row_for`
    would land it; anything else between push and position, as ever."""
    if b.op == "position" and wraps and whole_circle(b.source):
        return TURN_OP
    return NEXT_OP.get(b.op, "push")


def _op_text(b: Binding) -> str:
    if b.op == "set":
        return f"set {b.value:g}"
    if b.op == "step":
        return f"step {b.value:+g}"
    return OP_WORDS.get(b.op, b.op)


def _column(names: list[str]) -> float:
    """The control column: CONTROL_W, or the widest name and a gap."""
    sp = imgui.get_style().item_spacing.x
    widest = max((imgui.calc_text_size(n).x for n in names), default=0.0)
    return max(CONTROL_W, widest + 2 * sp)


def patch_controls(table) -> list[Binding]:
    """One factory row per control the profile's map puts on a layer — the
    controls a loadable patch may map (the invariant ones are the meta controller's)."""
    seen: set[str] = set()
    out = []
    inv = table.invariant_rows()
    for f in factory_desk(table.profile):
        if f.layer is None or f.source in seen or table.is_invariant(f, inv):
            continue
        seen.add(f.source)
        out.append(f)
    return out


# `unmapped`'s last answer, against the signature it was worked out for
_DARK: dict = {}


def _dark_signature(table) -> tuple:
    """Everything `unmapped` reads: the profile (its factory map), the MIDI
    roles (`is_primary`), and each row's source (scheme, device, channel,
    number — all `overlaps` compares), layer and enabled flag (which rows
    are invariant, which are the desk). The target too, though no answer
    reads it — cheap, and safe. Field values, never row identity."""
    return (table.profile, tuple(getattr(table, "midi_roles", ())),
            tuple((b.source, b.layer, b.enabled, b.target) for b in table.bindings))


def unmapped(table) -> list[Binding]:
    """The patch-layer controls the loaded patch leaves dark.
    A pairwise scan of the table (~10 ms on the environment), so the ROUTING page
    draw remembers the last answer until the table's signature changes."""
    sig = _dark_signature(table)
    if _DARK.get("sig") != sig:
        rows = table.desk()
        _DARK["rows"] = [f for f in patch_controls(table)
                         if not any(b.overlaps(f) for b in rows)]
        _DARK["sig"] = sig
    return list(_DARK["rows"])


def desk_target(p: Param) -> bool:
    """Can a desk control be put on this param? Not on a file path (a knob
    cannot set one), not on SHIFT's own param, and not on the desk's SAVE
    (a learned toggle or key would latch it on, and every bank
    pad's tap would then make a new loadable patch). One rule for the desk rows'
    target combo and for the menu's "Learn desk" (`Panel._desk_target`). Not
    on a meta param either: both of those land a preset-
    layer row."""
    return pad_target(p) and meta_refusal(p.id) is None


def pad_target(p: Param) -> bool:
    """Can a pad button be put on this param? `desk_target`'s rule but for a
    meta param, which takes one: a pad row is the meta controller's own, in
    `bindings.json`, and no loadable patch's (`routing.is_meta_row`)."""
    return p.kind is not Kind.TEXT and p.id not in (SHIFT_PARAM, SAVE_PARAM)


def _desk_targets(panel) -> list[Param]:
    return [p for p in panel.reg if desk_target(p)]


def desk(panel, router: Router) -> None:
    """The patch layer: control · target ▾ · op · ×, a line a row, then a
    dimmed line per loadable patch control this loadable patch leaves dark."""
    table = router.table
    rows = table.desk()
    elsewhere = desk_elsewhere(panel, table)
    if elsewhere is not None:
        imgui.text_colored(ui.RED, ui.fit_text(elsewhere, imgui.get_content_region_avail().x))
    ui._micro("desk  ·  patch layer")
    if imgui.is_item_hovered():
        ui.tooltip("The loaded patch's own controls on the APC40 (SHIFT off). "
                          "A control the patch leaves unmapped is dark and does nothing.")
    imgui.same_line()
    # (the click is the on-screen desk's, once it has one:
    # `ui_desk.click`.) The longest wording that fits beside the title; the
    # whole of it on hover
    full = ("new rows: right-click a param → Learn desk"
            + (", or click a control" if hasattr(ui.ui_desk, "click") else ""))
    room = imgui.get_content_region_avail().x
    short = full.replace("right-click a param → ", "")
    said = next((t for t in (full, short, short.replace("new rows:", "new:"))
                 if imgui.calc_text_size(t).x <= room),
                ui.fit_text(short.replace("new rows:", "new:"), room))
    imgui.text_colored(ui.FAINT, said)
    if said != full and imgui.is_item_hovered():
        ui.tooltip(full)
    sp = imgui.get_style().item_spacing.x
    op_w = imgui.calc_text_size("step +10").x
    dark = unmapped(table)
    col = _column([control_glyph(table, b) for b in (*rows, *dark)])
    dead = None
    drawn = 0
    for k, b in enumerate(rows):                 # k: its place unfiltered — the imgui id
        if not _shown(panel, router, ("desk", id(b)), control_hay, b):
            continue
        drawn += 1
        y0 = imgui.get_cursor_screen_pos().y
        imgui.push_id(f"desk{k}")
        _control_cell(table, b)
        imgui.same_line(col)
        picked = _param_combo(panel, "##target", b.target, -(op_w + ui.chip_w("×") + 2 * sp),
                              lambda: _desk_targets(panel))
        if picked:
            edit(panel, Command("move", b.target, {"source": b.source, "to_target": picked}),
                 label=f"remap {control_glyph(table, b)}")
        if b.target not in panel.reg and imgui.is_item_hovered():
            ui.tooltip(f"{b.target}: no such param — the control does nothing")
        imgui.same_line()
        imgui.text_disabled(_op_text(b))
        ui.flush_right(ui.chip_w("×"))
        imgui.push_style_color(imgui.Col_.text, ui.DIM)
        if ui.chip("×"):
            dead = b
        imgui.pop_style_color()
        if imgui.is_item_hovered():
            ui.tooltip("Take this control out of the patch — it goes dark")
        imgui.pop_id()
        _mark_line(panel, table, b, "desk", y0)
    if dead is not None:
        edit(panel, Command("unmap", dead.target, {"source": dead.source}),
             label=f"unmap {control_glyph(table, dead)}")
    for f in dark:
        if not _shown(panel, router, ("dark", f.source), control_hay, f, False):
            continue
        drawn += 1
        y0 = imgui.get_cursor_screen_pos().y
        _control_cell(table, f, ui.FAINT)
        imgui.same_line(col)
        imgui.text_colored(ui.FAINT, "unmapped — dark")
        _mark_line(panel, table, f, "desk", y0)
    if not drawn and (rows or dark):
        imgui.text_disabled(NO_MATCH)
    elif not rows:
        imgui.text_disabled("an empty desk — every patch control is dark")


# ---- the macros ----

def shared_bases(table) -> dict[str, list[str]]:
    """{param: [macro ids]} for every param more than one macro
    base-subscribes (the last write wins; the page marks it)."""
    by: dict[str, list[str]] = {}
    for mid, m in table.macros.items():
        for s in m.subs:
            if s.base is not None and mid not in by.setdefault(s.base, []):
                by[s.base].append(mid)
    return {pid: sorted(mids) for pid, mids in by.items() if len(mids) > 1}


def base_targets(panel) -> list[Param]:
    """What a base subscriber may set: a persisted, non-alias
    **performance** param — never a meta controller one, which a loadable patch never
    moves (`routing.base_refusal`) — and not a macro."""
    return [q for q in panel.reg if q.kind not in (Kind.TRIGGER, Kind.TEXT)
            and q.group != "macro" and base_refusal(q.id, panel.reg) is None]


def _route_combo(router: Router, s: Sub, width: float) -> tuple[str, str] | None:
    """The route a depth subscriber scales, over the table's performer rows:
    the (source, target) picked, or None."""
    routes = router.table.routes()

    def name(r: Binding) -> str:
        return f"{router.describe(r)} → {r.target}"
    cur = next((r for r in routes if (r.source, r.target) == s.depth), None)
    shown = name(cur) if cur is not None else f"{s.depth[0]} → {s.depth[1]} (no route)"
    imgui.set_next_item_width(width)
    picked = None
    if imgui.begin_combo("##route", shown):
        for i, r in enumerate(routes):
            sel, _ = imgui.selectable(f"{name(r)}##r{i}", r is cur)
            if sel:
                picked = (r.source, r.target)
        imgui.end_combo()
    return picked


def _sub(panel, router: Router, mid: str, s: Sub, shared: dict[str, list[str]], j: int = 0) -> bool:
    """One subscriber line, subscriber `j` of macro `mid`; True when it
    asked to be removed. An edit is ``edit_sub``, a from / to drag one
    undo step."""
    sp = imgui.get_style().item_spacing.x
    imgui.dummy(imgui.ImVec2(INDENT, 0))
    imgui.same_line()
    others = [m for m in shared.get(s.base, []) if m != mid] if s.base is not None else []
    mark = "shared" if others else ""
    right = 2 * SUB_W + ui.chip_w("×") + 3 * sp + (imgui.calc_text_size(mark).x + sp
                                                  if mark else 0.0)
    kind = "depth" if s.depth is not None else "base"
    imgui.text_disabled(f"{kind:<5}")
    imgui.same_line()
    label = f"subscriber of {mid}"
    if s.depth is not None:
        route = _route_combo(router, s, -right)
        if route is not None:
            edit(panel, Command("edit_sub", mid, {"at": j, "route": list(route)}), label=label)
        lo, hi, fmt = -DEPTH_MOD, DEPTH_MOD, "%+.2f"
        tip = "× the route's depth at the macro's 0 / 1 — a range may cross zero"
    else:
        picked = _param_combo(panel, "##base", s.base, -right, lambda: base_targets(panel))
        if picked:
            edit(panel, Command("edit_sub", mid, {"at": j, "base": picked}), label=label)
        lo, hi, fmt = 0.0, 1.0, "%.2f"
        tip = "the param's fader position at the macro's 0 / 1 — from > to runs the other way"
    imgui.same_line()
    for end, now, cell in (("from", s.lo, "lo"), ("to", s.hi, "hi")):
        changed, v = panel._raw_slider(end, now, lo, hi, f"{end} " + fmt, tip, SUB_W, num=False)
        if changed:
            drag(panel, f"sub.{mid}.{j}.{cell}", Command("edit_sub", mid, {"at": j, cell: v}),
                 label)
        if end == "from":
            imgui.same_line()
    if mark:
        imgui.same_line()
        imgui.text_colored(ui.WARN, mark)
        if imgui.is_item_hovered():
            ui.tooltip(f"{s.base} is set by {', '.join(others)} too — "
                              "the last write wins")
    ui.flush_right(ui.chip_w("×"))
    imgui.push_style_color(imgui.Col_.text, ui.DIM)
    kill = ui.chip("×")
    imgui.pop_style_color()
    if imgui.is_item_hovered():
        ui.tooltip("Remove this subscriber")
    return kill


def macros(panel, router: Router) -> None:
    """The eight macro knobs, each the panel's compact slider — so Learn,
    "Route a lane here…" and the `base → effective` readout under a
    performer come for free — with its label and its subscribers."""
    ms = panel.reg.group("macro")
    if not ms:
        return
    table = router.table
    ui._micro("macros")
    if imgui.is_item_hovered():
        ui.tooltip("Knobs that do nothing on their own: a base subscriber sets a "
                          "param as the knob turns, a depth subscriber scales a route")
    shared = shared_bases(table)
    sp = imgui.get_style().item_spacing.x
    routes = table.routes()
    drawn = 0
    for k, p in enumerate(ms):                   # a macro that matches is drawn whole
        if not _shown(panel, router, ("macro", p.id), macro_hay, p):
            continue
        drawn += 1
        imgui.push_id(f"macro{k}")
        m = table.macros.get(p.id)
        panel._label_cell(str(k + 1), width=MACRO_LABEL_W)
        imgui.set_next_item_width(MACRO_NAME_W)
        changed, text = ui.input_text_with_hint("##label", "label", m.label if m else "")
        if changed:                     # a burst of typing: one step
            drag(panel, f"label.{p.id}", Command("label_macro", p.id, {"label": text}),
                 f"label {p.id}", linger=LABEL_LINGER)
        imgui.same_line()
        # in a narrow pane the chips go on a row of their own
        chips = ui.chip_w("+ base", "+ depth") + sp
        roomy = imgui.get_content_region_avail().x - chips >= MACRO_SLIDER_MIN
        panel._slider(p.id, -chips if roomy else -1)
        if roomy:
            imgui.same_line()
        if ui.chip("+ base"):
            q = panel.reg.get("shape.1.bright") or base_targets(panel)[0]
            # from where the param sits to its fader's end
            s = base_sub(q)
            edit(panel, Command("add_sub", p.id, {"base": s.base, "lo": s.lo, "hi": s.hi}),
                 label=f"base subscriber of {p.id}")
        if imgui.is_item_hovered():
            ui.tooltip("A param whose base this knob sets")
        imgui.same_line()
        imgui.begin_disabled(not routes)
        if ui.chip("+ depth"):
            r = routes[0]
            edit(panel, Command("add_sub", p.id, {"route": [r.source, r.target], "lo": 0.0,
                                                  "hi": 1.0}),
                 label=f"depth subscriber of {p.id}")
        imgui.end_disabled()
        if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
            ui.tooltip("A route whose depth this knob scales" if routes
                              else "no routes to scale")
        if m is not None:
            dead = None
            for j, s in enumerate(m.subs):
                imgui.push_id(j)
                if _sub(panel, router, p.id, s, shared, j):
                    dead = j
                imgui.pop_id()
            if dead is not None:
                edit(panel, Command("remove_sub", p.id, {"at": dead}),
                     label=f"delete subscriber of {m.label or p.id}")
        imgui.pop_id()
    if not drawn:
        imgui.text_disabled(NO_MATCH)


# ---- the modifiers ----
#
# One block per modifier, under the routes:
#
#   mod 2  combine   [mod 1 smooth ▾] [0 sub ▾]        ▮▮▮▯▯ 0.42   ×
#          how ▾   balance ─────────
#
# The kind is fixed once added (a combo of `KINDS` beside "+ modifier"
# picks the next one's); each input is a combo over the route sources
# (`modifier_sources`: `_sources` plus every modifier's own lane); the
# params are the panel's own widgets over `mod.<n>.<p>` (so Learn, "Route
# a lane here…" and the base → effective readout come with them); the bar
# is the live output. Every edit is the loaded patch's (its dirty dot,
# one undo step); nothing is written.

MOD_KIND_W = 96.0        # the "+ modifier" kind combo
MOD_IN_W = 150.0         # an input's source combo
MOD_ID_W = 52.0          # "mod 2" beside the block
MOD_STACK_W = 76.0       # a stacked block's label column (GRAPH's side pane)


def mod_hay(panel, router: Router, m: Modifier) -> tuple[str, ...]:
    """What the filter searches on a modifier: its id, kind and inputs."""
    return (m.id, f"mod {m.n}", m.kind, *m.inputs)


def modifier_sources(panel, router: Router, mid: str | None = None) -> list[tuple[str, str]]:
    """(address, label) an input may read: every route source (`_sources`)
    and every modifier's output lane but `mid`'s own — a modifier reading
    itself is a loop (refused when no delay is in it)."""
    out = [(a, lb) for a, lb in _sources(panel, router) if not a.startswith("mod:")]
    out += [(m.address, f"mod {m.n} {m.kind}") for m in router.table.modifiers
            if m.id != mid]
    return out


def add_modifier(panel, kind: str, inputs=(), **params: float) -> dict | None:
    """"+ modifier": a new `kind` node into the loaded patch, its params
    declared (``add_modifier``); one undo step. The verb's result: the new
    modifier's ``id``."""
    return edit(panel, Command("add_modifier", kind, {"inputs": list(inputs),
                                                      "params": dict(params)}),
                label=f"add modifier {kind}")


def set_modifier_input(panel, mid: str, k: int, source: str) -> None:
    """Input `k` of modifier `mid` reads `source` from now on: the
    modifier replaced whole, its params at their bases (``modifier_input``),
    one undo step."""
    edit(panel, Command("modifier_input", mid, {"at": k, **({"source": source} if source else {})}),
         label=f"modifier input {mid}")


def remove_modifier(panel, mid: str) -> None:
    """The ×: the modifier and its params go, what fed it wired on to
    what it fed (``remove_modifier``). One undo step, with the library's
    marks (the modifier may be a GRAPH group's member; the table settles
    the group, the undo puts the member back)."""
    edit(panel, Command("remove_modifier", mid), label=f"delete modifier {mid}")


def modifier_output(router: Router, mid: str) -> float | None:
    """The modifier's output lane this frame; None while it is dormant."""
    m = router.table.modifier(mid)
    vec = router.feeds.get("mod")
    if m is None or vec is None or not 0 <= m.n < len(vec):
        return None
    u = float(vec[m.n])
    return None if math.isnan(u) else u


def _input_combo(panel, router: Router, m: Modifier, k: int,
                 srcs: list[tuple[str, str]], width: float) -> None:
    addrs = [a for a, _ in srcs]
    labels = [lb for _, lb in srcs]
    cur = _at(router, addrs, m.inputs[k]) if m.inputs[k] else -1
    shown = labels[cur] if cur >= 0 else (m.inputs[k] or "pick a source")
    imgui.set_next_item_width(width)
    if imgui.begin_combo(f"##in{k}", shown):
        for i, lb in enumerate(labels):
            sel, _ = imgui.selectable(f"{lb}##{i}", i == cur)
            if sel:
                if i != cur:                    # the one it reads: nothing to change
                    set_modifier_input(panel, m.id, k, addrs[i])
        imgui.end_combo()
    if imgui.is_item_hovered():
        ui.tooltip("What this modifier reads — an analyzer lane, a device's lane, "
                          "an LFO, or another modifier's output")


def _mod_bar(router: Router, m: Modifier) -> None:
    """The live output: a filled bar and its number; "dormant" while an
    input is not live."""
    u = modifier_output(router, m.id)
    h = imgui.get_frame_height()
    pos = imgui.get_cursor_screen_pos()
    dl = imgui.get_window_draw_list()
    x0, y0, x1, y1 = pos.x, pos.y + 3, pos.x + BAR_W, pos.y + h - 3
    dl.add_rect(imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1), ui.u32(ui.LINE), 4.0)
    if u is not None:
        w = (x1 - x0 - 2) * min(max(u, 0.0), 1.0)
        dl.add_rect_filled(imgui.ImVec2(x0 + 1, y0 + 1), imgui.ImVec2(x0 + 1 + w, y1 - 1),
                           ui.u32(imgui.ImVec4(0.92, 0.92, 0.92, 0.85)), 3.0)
    imgui.dummy(imgui.ImVec2(BAR_W, h))
    imgui.same_line()
    imgui.text_disabled("dormant" if u is None else f"{u:.2f}")
    if imgui.is_item_hovered():
        ui.tooltip(f"{m.address}: what a route on this modifier reads"
                          + (" — a trigger, 1 while it fires" if m.out == "trigger" else ""))


def modifiers(panel, router: Router) -> None:
    """The MODIFIERS strip: "+ modifier" with its kind, then each modifier
    — its inputs, its params, its live output, ×. A route reads one by
    picking ``mod <n>`` in its source combo."""
    table = router.table
    st = _state(panel)
    st.setdefault("mod_kind", "smooth")
    ui._micro("modifiers")
    if imgui.is_item_hovered():
        ui.tooltip("Nodes between a source and a route: curve, scale, smooth, "
                          "combine two, a threshold that fires, a one-frame delay")
    sp = imgui.get_style().item_spacing.x
    ui.flush_right(MOD_KIND_W + ui.chip_w("+ modifier") + sp)
    imgui.set_next_item_width(MOD_KIND_W)
    if imgui.begin_combo("##modkind", st["mod_kind"]):
        for kind in MOD_KINDS:
            sel, _ = imgui.selectable(kind, kind == st["mod_kind"])
            if sel:
                st["mod_kind"] = kind
        imgui.end_combo()
    imgui.same_line()
    if ui.chip("+ modifier"):
        add_modifier(panel, st["mod_kind"])
    if imgui.is_item_hovered():
        ui.tooltip("A new modifier of this kind; pick its input, then route its "
                          "output (mod <n>) like any source")
    mods = table.modifiers
    if not mods:
        imgui.text_disabled("no modifiers — routes read their sources as they are")
        return
    dead = None
    drawn = 0
    for m in mods:
        if not _shown(panel, router, ("mod", m.id), mod_hay, m):
            continue
        drawn += 1
        if modifier_block(panel, router, m):
            dead = m.id
        imgui.separator()
    if dead is not None:
        remove_modifier(panel, dead)
    if not drawn:
        imgui.text_disabled(NO_MATCH)


def modifier_block(panel, router: Router, m: Modifier, stacked: bool = False) -> bool:
    """One modifier's editor — its kind, its inputs (`_input_combo`), its
    live output, ×, its params as the panel's own widgets — the strip's
    block, and the GRAPH page's side pane for a selected
    modifier node, `stacked`: each input on a line of its own and each
    param under it, for a narrow column. True when its × was clicked (the
    caller removes it)."""
    reg = panel.reg
    sp = imgui.get_style().item_spacing.x
    dead = False
    imgui.push_id(f"mod{m.id}")
    panel._label_cell(f"mod {m.n}", width=MOD_ID_W)
    imgui.text_colored(ui.DIM, m.kind)
    srcs = modifier_sources(panel, router, m.id)
    if stacked:
        imgui.same_line()
        _mod_bar(router, m)
    for k in range(len(m.inputs)):
        if stacked:
            imgui.text_disabled(f"in {k + 1}" if len(m.inputs) > 1 else "in")
            imgui.same_line(MOD_STACK_W)
            _input_combo(panel, router, m, k, srcs, -1.0)
            continue
        imgui.same_line()
        _input_combo(panel, router, m, k, srcs, MOD_IN_W)
    if stacked:
        specs = MOD_PARAMS[m.kind]
        for s in specs:
            pid = f"{m.id}.{s.key}"
            if pid not in reg:
                continue
            if s.kind == "toggle":
                panel._check(pid, s.label)
                continue
            imgui.text_disabled(s.label)
            imgui.same_line(MOD_STACK_W)
            if s.kind == "enum":
                panel._combo(pid, -1.0)
            else:
                panel._slider(pid, -1.0)
        if m.kind == "smooth":                  # its feel working live (ui_feel)
            trace = ui_feel.sample(panel, ("mod", m.id), reading(panel, router, m.inputs[0]),
                                   modifier_output(router, m.id))
            ui_feel.draw(smooth_motion(m.params), trace, imgui.get_content_region_avail().x,
                         SMOOTH_PLOT_H)
        imgui.push_style_color(imgui.Col_.text, ui.DIM)
        dead = ui.chip("× remove")
        imgui.pop_style_color()
        if imgui.is_item_hovered():
            ui.tooltip("Remove this modifier — what fed it is wired straight on to what it fed")
        imgui.pop_id()
        return dead
    imgui.same_line()
    _mod_bar(router, m)
    ui.flush_right(ui.chip_w("×"))
    imgui.push_style_color(imgui.Col_.text, ui.DIM)
    if ui.chip("×"):
        dead = True
    imgui.pop_style_color()
    if imgui.is_item_hovered():
        ui.tooltip("Remove this modifier — what fed it is wired straight on to what it fed")
    specs = MOD_PARAMS[m.kind]
    if specs:
        imgui.dummy(imgui.ImVec2(MOD_ID_W, 0))
        width = (imgui.get_content_region_avail().x - MOD_ID_W) / len(specs) - sp
        for s in specs:
            pid = f"{m.id}.{s.key}"
            if pid not in reg:
                continue
            imgui.same_line()
            if s.kind == "toggle":
                panel._check(pid, s.label)
            elif s.kind == "enum":
                panel._combo(pid, width)
            else:
                panel._slider(pid, width)
    imgui.pop_id()
    return dead


# ---- the meta controller's rows, read-only ----

def meta_rows(panel, router: Router) -> None:
    """The invariant and global-layer MIDI rows: bindings.json's, shown so a
    loadable patch mapping one of them (dropped at load, in the head's notes) can
    be seen; never learned or edited here."""
    table = router.table
    inv, glob = _meta_rows(table)
    _heading("meta controller", "its own rows — edit bindings.json")
    col = _column([control_glyph(table, b) for b in (*inv, *glob)])
    had = bool(inv or glob)
    inv, glob = ([b for b in rows if _shown(panel, router, ("meta", id(b)), control_hay, b)]
                 for rows in (inv, glob))
    if had and not (inv or glob):
        imgui.text_disabled(NO_MATCH)
    for title, rows in (("invariant · both layers", inv), ("global layer · SHIFT on", glob)):
        if not rows:
            continue
        imgui.text_colored(ui.DIM, title)
        for b in rows:
            y0 = imgui.get_cursor_screen_pos().y
            _control_cell(table, b, ui.FAINT)
            imgui.same_line(col)
            op = _op_text(b)
            imgui.text_colored(ui.FAINT, b.target + ("" if op in ("abs", "toggle") else f"  {op}"))
            _mark_line(panel, table, b, "meta", y0)


# ---- the sinks ----

def sink_hay(panel, router: Router, b: Binding) -> tuple[str, ...]:
    """What the filter searches on a sink row: its source, the param's
    label, its port and the row's words."""
    pid = b.source.partition(":")[2] if b.scheme == "param" else None
    return (b.source, b.target, _label(panel, pid) if pid else "", router.describe(b))


def sinks(panel, router: Router) -> None:
    """The sink rows: what goes *out* — a param's effective value or a
    lane to a sink port (``param:shape.1.bright → bridge:3``), the meta controller's
    (bindings.json; sinks are meta controller). A row's checkbox and its × write the
    file now; a new one comes from a param's right-click → Learn sink ▸."""
    table = router.table
    rows = table.sinks(enabled=False)
    _heading("sinks", "the meta controller's — out to a sink · right-click a param: Learn sink")
    if not rows:
        imgui.text_disabled("nothing goes out")
        return
    shown = [b for b in rows if _shown(panel, router, ("sink", id(b)), sink_hay, b)]
    if not shown:
        imgui.text_disabled(NO_MATCH)
    dead = None
    for k, b in enumerate(rows):
        if not any(b is x for x in shown):
            continue
        imgui.push_id(f"sink{k}")
        changed, on = ui.checkbox("##on", b.enabled)
        if changed:
            b.enabled = on
            table.write()
        imgui.same_line()
        (imgui.text if b.enabled else imgui.text_disabled)(router.describe(b))
        imgui.same_line()
        if ui.chip("×"):
            dead = b
        if imgui.is_item_hovered():
            ui.tooltip("Stop sending this — bindings.json is written now")
        imgui.pop_id()
    if dead is not None:
        table.remove(dead)
        table.write()


# ---- the page ----

def _find_w(on: bool) -> float:
    """What the pointer line's right side takes: the field and its × while
    it holds text (`+ route` is the GRAPH page's drag)."""
    sp = imgui.get_style().item_spacing.x
    return FIND_W + sp + (ui.chip_w("×") + sp if on else 0.0)


def _find_field(panel) -> None:
    """The filter, on the pointer line and flush right: the field and,
    while it holds text, the × that empties it. Emptying it is one state write — `_state(panel)["find"] = ""`. Drawn
    before the rows: it starts the frame's set of drawn lines."""
    st = _state(panel)
    on = bool(st["find"].strip())               # spaces alone filter nothing
    ui.flush_right(_find_w(on))
    imgui.set_next_item_width(FIND_W)
    _, st["find"] = ui.input_text_with_hint("##rows", "filter", st["find"])
    if st.get("unfind"):
        # a desk click cleared the filter (`goto`); a field that had the
        # keyboard at that moment writes its edit buffer back on the frame
        # it lets go of it — the clear holds until it has
        st["find"] = ""
        st["unfind"] = imgui.is_item_active()
    # a widget in use other than this field holds the lines it is on (`_shown`)
    st["hold"] = not imgui.is_item_active() and (
        imgui.is_any_item_active() or imgui.is_popup_open("", imgui.PopupFlags_.any_popup))
    st["kept"], st["drawn"] = st["drawn"], set()
    if imgui.is_item_hovered():
        ui.tooltip("Show only the lines that say every word typed: a glyph (d3), "
                          "a param (kaleido), a source (lfo 1)")
    imgui.same_line()
    if on:
        imgui.push_style_color(imgui.Col_.text, ui.DIM)
        if ui.chip("×##find"):
            st["find"] = ""
        imgui.pop_style_color()
        if imgui.is_item_hovered():
            ui.tooltip("Clear the filter — every row is shown")
        imgui.same_line()


def page(panel, dt: float) -> None:
    router = router_of(panel)
    ui._micro("routing")
    if router is None:
        imgui.separator()
        imgui.text_disabled("no router attached")
        return
    head(panel, router)
    imgui.separator()
    _pick_row(panel)            # the picked desk control: `_mark_line` frames and scrolls to it
    st = _state(panel)
    if st["find"].strip():                      # filtered: say so, in red
        n, m = found(panel, router)
        imgui.text_colored(ui.RED, f"{n} of {m} rows")
        if imgui.is_item_hovered():
            ui.tooltip("The filter hides the rest — × beside it shows every row")
    else:
        # the routes and the modifiers are the canvas's;
        # their line here points there
        room = (imgui.get_content_region_avail().x - _find_w(False)
                - imgui.get_style().item_spacing.x)
        imgui.text_disabled(ui.fit_text(POINTER, room))
        if imgui.is_item_hovered():
            ui.tooltip(POINTER_TIP)
    _find_field(panel)
    imgui.dummy(imgui.ImVec2(0, 0))             # ends the line the field leaves open
    # the desk, the macros, the meta controller and the sinks scroll together if
    # they must; the head and the pointer stay put
    if imgui.begin_child("##routes", imgui.ImVec2(0, 0)):
        # a child does not inherit its parent's wrap: a long target wraps at this one's edge
        imgui.push_text_wrap_pos(0.0)
        desk(panel, router)
        imgui.separator()
        macros(panel, router)
        imgui.separator()
        meta_rows(panel, router)
        imgui.separator()
        sinks(panel, router)
        imgui.pop_text_wrap_pos()
        # every line is drawn: a control with no line (dark on the global
        # layer) has nothing to scroll to
        st["goto"] = None
    imgui.end_child()
