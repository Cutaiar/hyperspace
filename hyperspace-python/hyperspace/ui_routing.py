"""The ROUTING page — one page over the loaded patch.

Top to bottom: the **head** (the loaded patch's name, its dirty dot,
save / as over it by the library's ``save`` and ``save_as`` — a factory one
gets a user shadow, `Library.overwrite` — and the desk's layer, PRESET or GLOBAL, SHIFT's latch; then what the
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
(the invariant and global-layer MIDI rows, read-only: meta.desk's,
never learned or edited here).

Every edit here changes the live table — the routes, the desk, the
macros — and so the loaded patch's dirty dot (`LoadedPatch.signature`);
**no file is written**. Only a save (this head's, the PRESETS page's
strip, ⇧F) writes the loadable patch. New desk rows come from Learn (right-click
a control, then move a knob or button — midi.py's `_learned`).

The routes. Rows are the router's `push` / `position` routes from
an analyzer's `lane@<id>:i` (and `ext:i` / `hand:<name>` when the bridge / hands feed
them), each control under its label, two columns:

  [on] source ▾                      ×
  drives      target ▾
  ◉ amount                  live  ▮▮▮▯▯│
  feel        spring ▾      spring     smooth ▾
  ○ time      500 ms      ○ bounce     0 %
  (its shape, and the feel working live)
  ▸ set-up    acts as, rest, scaled by, only while

The feel (motion.py) is auto, follow, spring or still: auto is
the source's own feel (the pad's, for a stick), still is none at all, and
follow / spring are the row's own, with their knobs — attack and release
about rest, or a spring's preset, time (its perceptual duration) and
bounce — and under them the feel's shape and the feel working live beside
it: the reading and what the feel makes of it (ui_feel). A turn reads no
feel and draws none of these.

The set-up is folded: how the row acts (push, position, and turn from a
whole-circle lane onto a target that wraps), its rest, what scales it and
the switch it waits for. Shut, a line under it says what is set there.

The target is a searchable combo over every modulatable param, grouped
by registry group; amount is the route's depth, signed — ±1 in norm units for `push` (1 puts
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
effective norm, so a route can be read working; on a client's lane no
client feeds now (the routing read's ``stale``: it stopped sending, or
went) the fill is dim and "stale" follows it, the value held. Edits land on the table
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
panel's client queues for the next scene-setter slot (`edit`, `drag`:
``route``, ``enable``, ``move``, ``tune``, ``gate``, ``unmap``), one undo
step each, its reply heard at the panel's frame after it lands, and one that
lands on a taken target, or beside a pair's mapping, is a question the
engine asks (`surface.questions`), drawn and answered here
(`asked_question`, `answer_route`); *Replace* lands through
`Bindings.replace_owner`, which removes whoever owns the target *when the
answer comes*. A cable on GRAPH asks the same way (its cable verbs), and a
hand learn the MIDI (`learn.Learn`) had to hold is the same question, read
off the Learn by the engine. `answer` settles the Replace / Keep up
(`prompt`); *Replace* changes the loaded patch's routes and writes no file. The owner is named the way its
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

The routes, macros, modifiers and sinks are drawn from the routing read
(`table_read`: `PanelClient.routing`, `Surface.routing`), once a frame:
each route's cells, its source's reading and its feel's, the sources and
gates offered, the macros and modifiers as the table holds them, the
head's notes. The desk and meta controller sections are drawn from the desk
lines (`desk_lines`: `PanelClient.desk_lines`, `Surface.desk_lines`), the
head from the library's reads and the Learn's, and every param combo from
the params read by rule (`offered`: `PanelClient.params`, `Surface.params`).

A deck with no router (the routing read's ``router``) draws "no router
attached" and nothing else. Right-click
on any widget elsewhere offers "Route a lane here…" (`ctx_item`): a
`lane@<id>:<selected band>` of the analyzer the desk controls → that param `push`
route at `learn.LANE_DEPTH`
(the calm depth a band lane lands at everywhere), and the page opens on it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

from imgui_bundle import imgui

from . import (
    motion,
    ui,
    ui_client,
    ui_feel,
    ui_fields,
    ui_keywheel,
    ui_kit,
    ui_loadable,
    ui_sections,
)
from .graphmodel import RowRef
from .learnspec import (
    CANCEL,
    KEEP_BOTH,
    LANE_DEPTH,
    META_UNDO,
    TAKE_OVER,
)
from .libraryspec import LOADABLE
from .motion import Motion
from .routespec import MODIFIER_KINDS as MOD_KINDS
from .routespec import TURN_OP
from .surface import Command, picks
from .surface.picks import undriven
from .surface.questions import wire_sides

NAMING = "routing.preset"  # the head's save as name field (ui_loadable._name_field)
DEPTH_MOD = 1.0           # ±, the depth slider's throw
OP_NAMES = {"push": "push", "position": "position", "turn": "turn"}     # what each one's amount means: DEPTH_TIP
DEPTH_TIP = {"push": " — 1 is the full throw at a lane's asymptote",
             "position": " — a fraction of the target's throw; 1 is all of it",
             "turn": " — of the target's throw per whole turn of the source; 1 is one for one"}
BAR_W = 56.0
STALE = "stale"          # after the live bar: the client feeding this lane stopped or went
STALE_TIP = "The client feeding this lane has stopped sending or gone: the lane holds its last value"
AUTO = "auto"            # the chip that gives a push row its source's rest back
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
# the feels a route can have (motion.py), as the picker says them: auto is the
# source's own (Router.feel_of), still turns even that off
FEELS = {None: "auto", "follow": "follow", "spring": "spring", "off": "still"}
AMOUNT_R = 26.0          # px, the amount's knob: the one a cable is played with
SET_UP = {"title": "set-up", "note": "How the cable acts, its rest, what scales it and "
          "the switch it waits for", "risk": ""}
FEEL_PLOT_H = 44.0       # the feel's live plot, the line under them, the row's width
SMOOTH_PLOT_H = 56.0     # a smooth modifier's, under its params in GRAPH's side pane
NO_MATCH = "no row matches"
BASE_FIRST = "shape.1.bright"  # the param a new base subscriber starts on, where the patch has it
LABEL_LINGER = 1.0       # s without a keystroke that ends a macro label's typing, one step


# the pickers' rules for one param, a param or its view (`surface.picks`): what
# the menus ask of the param they are open on
route_target = picks.route_target
desk_target = picks.desk_target
pad_target = picks.pad_target


# ---- state on the panel ----

EMPTY = {"routes": [], "sources": [], "gates": [], "macros": {}, "shared": {}, "modifiers": [],
         "mod_sources": [], "sinks": [], "dropped": [],
         "notes": {"dropped": [], "table": [], "loops": []}, "router": False,
         "listens": [], "inputs": [], "listen_to": [], "point_to": []}
NO_LINES = {"layer": "preset", "picked": None, "away": "", "desk": [], "dark": [],
            "invariant": [], "global": []}


def table_read(panel) -> dict:
    """The deck's routes, macros, modifiers and sinks as this page draws
    them (`PanelClient.routing`, `Surface.routing`), read once a frame;
    empty with no client, or when the read was refused."""
    c = ui_client.of(panel)
    return (c.routing() if c is not None else None) or EMPTY


def _route_of(panel, key: tuple[str, str, str, bool]) -> dict | None:
    """Route `key` (`graphmodel.row_key`: its source, target, op and switch)
    as the routing read has it: the first of the same four."""
    return _first(panel, lambda read: next(
        (r for r in read["routes"] if (r["source"], r["target"], r["op"], r["enabled"]) == key),
        None))


def _first(panel, find):
    """What `find` finds in the routing read; on a miss, in a fresh read (GRAPH
    writes the table in place, after this frame's read)."""
    got = find(table_read(panel))
    if got is None:
        c = ui_client.of(panel)
        fresh = c.routing(fresh=True) if c is not None else None
        got = find(fresh) if fresh is not None else None
    return got


def desk_lines(panel) -> dict:
    """The table's MIDI rows as the desk and meta controller sections list
    them (`PanelClient.desk_lines`), read once a frame and again after an
    edit lands (`edit`); `NO_LINES` with no client or no table."""
    st = _state(panel)
    now = imgui.get_frame_count()
    if st.get("lines_at") != now:
        c = ui_client.of(panel)
        got = c.desk_lines() if c is not None else None
        st["lines"], st["lines_at"] = got if got is not None else NO_LINES, now
    return st["lines"]


def offered(panel, rule: str, **args) -> list[dict]:
    """The params picker rule `rule` keeps, each as a combo draws it
    (`PanelClient.params`); none with no client."""
    c = ui_client.of(panel)
    return c.params(rule, **args) if c is not None else []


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

def matches(panel, text: str, *hay: str) -> bool:
    """Does a line that says `hay` pass the filter `text`? Lower-case;
    `text` is split on spaces and every word must be a substring of some
    string in `hay`. An empty filter passes everything. Pure: nothing is
    read from `panel` (what a line says is its caller's —
    `control_hay`, `macro_hay`, `mod_hay`, `sink_hay`)."""
    words = text.lower().split()
    if not words:
        return True
    said = "\n".join(h for h in hay if h).lower()
    return all(w in said for w in words)


def _shown(panel, key, hay, *args) -> bool:
    """Is this line drawn? Every line while the filter is empty (nothing is
    asked of the line then: `hay(panel, *args)` is not called);
    else a line that `matches` — and a line that was drawn last frame, for
    as long as a widget is in use or a popup is open (`st["hold"]`, set
    where the field is drawn), so a row being edited does not vanish under
    the hand the moment the edit stops it matching (a macro's label
    retyped, a target picked, a depth dragged). `key` names the line
    across frames."""
    st = _state(panel)
    if not st["find"].strip():
        return True
    hit = (matches(panel, st["find"], *hay(panel, *args))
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


def _pick_row(panel) -> str | None:
    """The picked desk control (`Learn.control`, as the desk lines say it),
    or None; a `goto` for a control no longer picked is dropped."""
    st = _state(panel)
    source = desk_lines(panel)["picked"]
    if st.get("goto") is not None and st["goto"] != source:
        st["goto"] = None
    st["marked"] = 0            # lines framed this draw (the tests read it)
    return source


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


def _mark_line(panel, line: dict, y0: float) -> None:
    """After a desk or meta controller line is drawn (`y0`: where it began): the
    picked control's line on the layer up (the line's ``marked``,
    `surface.desks.lines`) gets the red frame for as long as it is picked,
    and a pending `goto` scrolls the rows' child to it, once. The scroll
    is the child's (`##routes`): the page itself never scrolls."""
    st = _state(panel)
    if not line["marked"]:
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


def control_hay(panel, line: dict, mapped: bool = True) -> tuple[str, ...]:
    """What a desk, dark or meta controller line says: the glyph, Akai's name, the
    source, and — a mapped line — the target and its label (a dark line's
    target is the factory's: not this loadable patch's)."""
    hay = (line["glyph"], line["name"], line["source"])
    return (*hay, line["target"], _label(panel, line["target"])) if mapped else hay


def macro_hay(panel, mid: str) -> tuple[str, ...]:
    """What a macro says: its id, its label, and each subscriber's param
    (and its label) or route (as the subscriber's combo names it)."""
    read = table_read(panel)
    m = read["macros"].get(mid) or {"label": "", "subs": []}
    hay = [mid, m["label"]]
    for s in m["subs"]:
        if s["route"] is not None:
            hay += list(s["route"])
            hay += [r["words"] for r in read["routes"]
                    if [r["source"], r["target"]] == list(s["route"])]
        else:
            hay += [s["base"], _label(panel, s["base"])]
    return tuple(hay)


def found(panel) -> tuple[int, int]:
    """(lines the filter leaves, lines there are) over the whole page: the
    desk's rows and its dark controls, the macros, the meta controller's rows,
    the sinks, the listening tags and the named inputs (the routes and the
    modifiers are GRAPH's)."""
    text, lines = _state(panel)["find"], desk_lines(panel)
    read = table_read(panel)
    hays = [control_hay(panel, ln) for ln in lines["desk"]]
    hays += [control_hay(panel, ln, mapped=False) for ln in lines["dark"]]
    hays += [macro_hay(panel, mid) for mid in read["macros"]]
    hays += [control_hay(panel, ln) for ln in (*lines["invariant"], *lines["global"])]
    hays += [sink_hay(panel, s) for s in read["sinks"]]
    hays += [listen_hay(panel, r) for r in read["listens"]]
    hays += [input_hay(panel, i) for i in read["inputs"]]
    return sum(matches(panel, text, *h) for h in hays), len(hays)


def edit(panel, *commands: Command, label: str = "") -> ui_client.Asked:
    """`commands`, the table's verbs, queued as one undo step
    (`PanelClient.ask`); what comes of it is the first command's result, or
    None when refused (the refusal's words on the head) or with no client. A
    verb that asks (Replace / Keep, a pair's overlap) comes to its result
    naming the question, and the modal draws it (`route_asked`)."""
    client = ui_client.of(panel)
    if client is None:
        return ui_client.Asked.now(None)
    st = _state(panel)

    def heard(reply) -> dict | None:
        st["lines_at"] = None           # the desk lines are read again
        if not reply.ok:
            st["error"] = f"routing: {reply.refusal.words if reply.refusal else ''}"
            return None
        st["error"] = ""
        return reply.results[0] if reply.results else {}
    return client.ask(*commands, label=label, heard=heard)


def drag(panel, key: str, command: Command, label: str = "", linger: float = 0.0) -> None:
    """`command`, a table verb, as this frame's write of drag `key` (a
    slider held, a field typed in): one undo step however long the drag
    runs, ending `linger` seconds after its last write with no button down."""
    client = ui_client.of(panel)
    if client is not None:
        client.drag(key, command, label=label, linger=linger)


def _route_args(r: dict) -> dict:
    """How a verb names route `r` (a row of `Surface.routing`): its source
    and op (its id is its target)."""
    return {"source": r["source"], "op": r["op"]}


def _row_args(r: dict) -> dict:
    """How ``tune`` and ``move`` name route `r`: its source, op and whether
    it is enabled (a sleeping row may sit beside an awake one of its op)."""
    return {**_route_args(r), "enabled": bool(r["enabled"])}


def add_route(panel, target: str, source: str | None = None, depth: float = LANE_DEPTH,
              op: str = "push") -> ui_client.Asked:
    """A new `push` row from the selected band's lane of the analyzer the desk
    controls (or `source`) to target, into the loaded patch (no file written),
    by ``route``: it rests where its source does and travels on the default
    feel (`motion.DEFAULT_ROUTE_FEEL`, the `smooth` spring). What comes of
    it (`edit`) is the verb's result; it names the question when the target already has a performer
    or the row would stand beside a pair's mapping (the modal is up, and
    *Replace* puts the row in). None when refused: no source and no
    analyzer, or the referee's words, said on the head."""
    args = {"depth": depth, "op": op, **({"source": source} if source else {})}
    return edit(panel, Command("route", target, args), label=f"route into {target}")


def asked(result: dict | None) -> bool:
    """Did the verb's `result` ask a question rather than land?"""
    return result is not None and "question" in result


# ---- the prompt: one performer per target, so a second one asks ----

def say_pair(panel, words: str) -> None:
    """Where every page shows it: the status line's news (`PanelClient.note`)."""
    client = ui_client.of(panel)
    if client is not None and words:
        client.note(words)


def _move_source(panel, r: dict, source: str) -> ui_client.Asked:
    """A row's source combo (``move``): onto a pair whose poles have rows, it asks."""
    return edit(panel, Command("move", r["target"], {**_row_args(r), "to_source": source}),
                label=f"move {r['target']}")


def _retarget(panel, r: dict, picked: str) -> ui_client.Asked:
    """A row's target combo (``move``): onto a taken target, it asks Replace / Keep."""
    return edit(panel, Command("move", r["target"], {**_row_args(r), "to_target": picked}),
                label=f"move {r['target']}")


def _tune(panel, r: dict, label: str, **cells) -> ui_client.Asked:
    """Route `r`'s cells set (``tune``), one undo step."""
    return edit(panel, Command("tune", r["target"], {**_row_args(r), **cells}), label=label)


def prompt(panel) -> dict | None:
    """The Replace / Keep question up now (`Question.to_json`), or None."""
    return next((q for q in _client_questions(panel) if q.get("type") == "replace"), None)


def answer(panel, replace_it: bool) -> ui_client.Asked:
    """*Replace* (True) or *Keep* (False) for the Replace / Keep question
    up: the engine's (``answer``), whoever asked it — a client's route, a
    cable on GRAPH, or a learn — its undo step the answer's. Replace changes
    the loaded patch's routes — no file is written."""
    q = prompt(panel)
    if q is None:
        return ui_client.Asked.now(None)
    return answer_route(panel, q, "replace" if replace_it else "keep")


# ---- the conflict sheet — a spawn's question ----
#
# The engine's ``spawn`` question: a patch whose control rows collide with the
# loadable patch's, or whose devices this Mac has set up differently.
# Its `detail` says each conflict and device in words; the answers a person
# picks before pressing Spawn (index → "patch" / "preset", every row the
# patch's at first; a device by role, this Mac's at first) are this
# panel's until it answers (`sides`). The same modal draws it, ahead of the
# Replace / Keep question, wider. While it is open the hands learn nothing
# (the engine holds the `Learn`).

SHEET_W = 560.0
DEVICE_SHEET_TIP = ("Each device: which setup it has, this Mac's or the group's. The "
                    "group's changes it in the meta controller")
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
    """The sheet's device rows (`sheet`'s landing): each role this Mac has
    set up differently, (its setup here, the group's)."""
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
    ``"preset"`` (this Mac's). The answers are keyed by role beside
    the conflicts' indexes."""
    q = engine_question(panel, "spawn")
    if q is not None and any(x["role"] == role for x in (q.get("detail") or {}).get("devices", ())):
        _sides(panel, q)[role] = which


def keep_all(panel, which: str = "preset") -> None:
    """**keep all existing** (every control row to the loadable patch) — or, with
    ``"patch"``, **take all** (every control row back to the patch). The device
    rows are not touched: each is answered on its own, since the group's
    setup changes the meta controller."""
    q = engine_question(panel, "spawn")
    if q is not None:
        sides = _sides(panel, q)
        for k in range(len((q.get("detail") or {}).get("conflicts", ()))):
            sides[k] = which


def settle_sheet(panel, go: bool) -> ui_client.Asked:
    """**Spawn** (`go`: the whole landing with this panel's answers, one undo
    step) or **Cancel** (nothing lands, no undo step): the spawn's question
    answered. What comes of it: the refusal of a spawn the engine would not
    land (said on the head; the question is then cancelled), else None."""
    q = engine_question(panel, "spawn")
    if q is None:
        return ui_client.Asked.now(None)
    if answering(panel, q["id"]):
        return answering(panel, q["id"]).then(lambda _: None)
    if not go:
        return answer_question(panel, q, "cancel").then(lambda _: None)

    def landed(reply) -> str | None:
        if reply is None or reply.ok:
            return None
        why = reply.refusal.words if reply.refusal is not None else ""
        then = _state(panel).setdefault("on_answer", {}).pop(q["id"], None)
        if then is not None:
            then("spawn", {"refused": why})
        answer_question(panel, q, "cancel")
        return why
    return answer_question(panel, q, "spawn", wire_sides(_sides(panel, q))).then(landed)


# ---- the engine's questions, as the modal draws and answers them ----
#
# A question the engine holds (`surface.questions`) is read off the panel's
# client each frame (`PanelClient.questions`) and answered with ``answer``,
# queued as every command is (`PanelClient.ask`): the sheet stays drawn until
# the engine closes the question, and while this panel's answer is on its way
# (`answering`) a second click sends no second answer. What the panel does
# once its own question is answered (its words on the head) is kept by the
# question's id (`on_answer`) and run when the answer's reply is heard.


def engine_question(panel, kind: str) -> dict | None:
    """The engine's open question of `kind` first asked (`Question.to_json`), or
    None. A panel with no client yet has none open: reading makes it none."""
    client = panel.__dict__.get("client")
    if client is None:
        return None
    return next((q for q in client.questions() if q.get("type") == kind), None)


def answer_route(panel, q: dict, choice: str) -> ui_client.Asked:
    """A route's question answered (`answer_question`), its words said where
    every page shows them (`say_pair`) once its reply is heard; what comes of
    it is the reply."""
    _state(panel).setdefault("answered", set()).add(q["id"])

    def said(reply):
        if reply is not None and reply.ok and reply.results:
            say_pair(panel, str(reply.results[0].get("said") or ""))
        return reply
    return answer_question(panel, q, choice).then(said)


def _client_questions(panel) -> list[dict]:
    client = panel.__dict__.get("client")
    return [] if client is None else client.questions()


def asked_question(panel) -> dict | None:
    """The engine's open Replace / Keep or pair question first asked: a
    route's or a cable's a client asked, or a Learn's (no client asked it)."""
    return next((q for q in _client_questions(panel) if q.get("type") in ("replace", "pair")),
                None)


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


def answering(panel, qid: str) -> ui_client.Asked | None:
    """This panel's answer to question `qid` while it is on its way, or None."""
    return _state(panel).setdefault("answering", {}).get(qid)


def answer_question(panel, q: dict, choice: str, sides: dict | None = None) -> ui_client.Asked:
    """Answer engine question `q` with `choice` (and a spawn's `sides`),
    queued (``answer``); what comes of it is the reply, or None with no
    client. While this panel's answer is on its way, another is not sent:
    the one on its way is returned. Answered, what this panel asked to do
    then (`on_answer`) runs with the reply's result."""
    client = ui_client.of(panel)
    if client is None:
        return ui_client.Asked.now(None)
    held = _state(panel).setdefault("answering", {})
    if q["id"] in held:
        return held[q["id"]]
    args = {"choice": choice, **({"sides": sides} if sides is not None else {})}

    def heard(reply):
        held.pop(q["id"], None)
        if reply.ok:
            then = _state(panel).setdefault("on_answer", {}).pop(q["id"], None)
            if then is not None:
                then(choice, reply.results[0] if reply.results else {})
        return reply
    got = held[q["id"]] = client.ask(Command("answer", q["id"], args), heard=heard)
    return got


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
    for key in ("on_answer", "sides", "answering"):
        held = _state(panel).get(key)
        if held:
            for qid in [k for k in held if k not in open_ids]:
                del held[qid]


# ---- the removal sheet — deleting devices from the meta controller ----
#
# The engine's ``removal`` question: the roles to take out of the meta controller,
# each role's words and the routes that go dormant (its `detail`). The same
# modal draws it, at the Replace / Keep prompt's width, and holds the hands' learn.

REMOVAL_TIP = ("The meta controller's devices are every patch's: removing one takes it "
               "out for all of them, and no patch file is touched")
DORMANT_TIP = ("A row whose source is gone rests, and stays in the patch; it wakes when "
               "a device of the same role is back")


def removal_sheet(panel):
    """(removal, names) of the removal question open now, or None: `removal`'s
    `roles` and `dormant` as the engine counted them, `names` each role's words."""
    q = engine_question(panel, "removal")
    if q is None:
        return None
    d = q.get("detail") or {}
    return (SimpleNamespace(roles=tuple(d.get("roles", ())), dormant=int(d.get("dormant", 0))),
            dict(d.get("names", {})))


def settle_removal(panel, go: bool) -> ui_client.Asked:
    """**Remove** (`go`) or **Cancel** (nothing changes): the removal question
    answered; what comes of it is the words said, or None with no question
    open."""
    q = engine_question(panel, "removal")
    if q is None:
        return ui_client.Asked.now(None)

    def said(reply) -> str | None:
        if reply is None:
            return None
        if not reply.ok:
            return reply.refusal.words if reply.refusal is not None else ""
        return str(reply.results[0].get("said") or "") if reply.results else ""
    return answer_question(panel, q, "remove" if go else "cancel").then(said)


def _removal_body(panel, q: dict) -> None:
    """The sheet's body: what leaves the meta controller, the routes that rest, **Remove** /
    **Cancel**."""
    d = q.get("detail") or {}
    names = d.get("names", {})
    ui._micro("remove from the meta controller")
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
    if imgui.is_item_hovered():
        ui.tooltip(REMOVAL_TIP)
    imgui.same_line()
    if ui.chip("Cancel##removal"):
        answer_question(panel, q, "cancel")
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
    if imgui.is_item_hovered():
        ui.tooltip("Land the patch with these answers — one undo step")
    imgui.same_line()
    if ui.chip("Cancel##sheet"):
        settle_sheet(panel, False)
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


def _device_rows(setups, panel, choices) -> None:
    """The sheet's device rows: per role this Mac has set up
    differently, **this Mac's** / **the group's**, lit as answered
    (this Mac's at first: nothing is changed unasked)."""
    imgui.spacing()
    imgui.text_disabled(f"{len(setups)} device{'' if len(setups) == 1 else 's'} this "
                        "Mac has set up differently: which keeps each?")
    if imgui.is_item_hovered():
        ui.tooltip(DEVICE_SHEET_TIP)
    for x in setups:
        role, have, mine = x["role"], x["here"], x["group"]
        imgui.text(f"{role}:")
        imgui.indent()
        if ui.lit_chip(f"this Mac's: {_short(device_words(have))}##sheet.{role}.env",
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
    """The engine's open questions, drawn by the panel every frame — before
    anything else it draws, so a question shows on any page, with the
    panel hidden or collapsed; a learn can come from anywhere. A question
    withdrawn while the modal was up (a new learn armed, the table moved)
    closes it. A spawn's conflict sheet first, in the same popup, wider
    (`SHEET_W`), then the device removal, then a Replace / Keep or a pair's
    overlap (`asked_question`: a client's ``route`` or ``connect``, or a
    learn). While any is open the engine holds the shared `Learn`
    (`questions.Asked.observe`: the hands learn nothing)."""
    st = _state(panel)
    sq = engine_question(panel, "spawn")
    rq = engine_question(panel, "removal")
    aq = asked_question(panel)
    client = panel.__dict__.get("client")
    _forget_answers(panel, {q["id"] for q in client.questions()} if client is not None else ())
    st["modal"] = False                 # did the modal draw this frame (tests read it)
    st["sheet"] = False                 # …and was it the spawn's sheet
    st["removal"] = False               # …or the removal's
    if sq is None and rq is None and aq is None:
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
    if rq is not None:
        st["removal"] = True
        _removal_body(panel, rq)
        imgui.end_popup()
        return
    if aq is None:                      # (the early return above: one of the three is up)
        imgui.end_popup()
        return
    if aq.get("asker") is not None:     # a Learn's says its own words when it goes
        st.setdefault("shown", {})[aq["id"]] = (aq.get("detail") or {}).get("asks") or aq["words"][-1]
    (_asked_pair_body if aq["type"] == "pair" else _asked_replace_body)(panel, aq)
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
    if imgui.is_item_hovered():
        ui.tooltip(f"{d.get('performer', '')} lets go; {d.get('asks', '')}")
    imgui.same_line()
    if ui.chip("Keep##asked"):
        answer_route(panel, q, "keep")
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
        if imgui.is_item_hovered():
            ui.tooltip(tip)


META_LINE = "the meta controller's: tuned before the show"
PER_DECK_LINE = "the meta controller's: one per deck, a person's own"


def ctx_item(panel, p) -> None:
    """The context menu's line: route the selected band's lane to this param
    (`p`, a param or its view: the one an alias stands for, as the params
    read has it)."""
    c = ui_client.of(panel)
    if c is None:
        return
    pid = (c.target(p.id) or p.id) if p.alias else p.id
    got = c.params("any", ids=[pid])
    if not got:
        return
    real = got[0]
    if real["meta"] is not None:        # the refusal, in words
        imgui.text_disabled(META_LINE if real["shared"] else PER_DECK_LINE)
        if imgui.is_item_hovered():
            ui.tooltip(real["meta"])
        return
    if not real["modulatable"]:
        imgui.text_disabled("not modulatable")
        return
    if imgui.menu_item_simple("Route a lane here…"):
        def landed(got: dict | None) -> None:
            if got is not None and not asked(got):     # GRAPH selects it, its row in the pane
                _state(panel)["reveal"] = RowRef(got["source"], pid, got["op"])
        add_route(panel, pid).then(landed)


# ---- the rows ----

def _sources(panel) -> list[tuple[str, str]]:
    """(source, label) the combo offers (`surface.rows.offered_sources`):
    each analyzer's lanes first, by its name and the band's, then each
    continuous scheme that is around, by its adapter's names."""
    return [(a, lb) for a, lb in table_read(panel)["sources"]]


def _gate_combo(panel, r: dict, gates: list, width: float) -> None:
    """Which switch has to be held for this row to act, or none; a pick
    writes the switch's address (its name, where it has one)."""
    labels = ["no gate"] + [lb for _, lb in gates]
    addrs: list[str | None] = [None, *(a for a, _ in gates)]
    cur = r["at_gate"]
    if cur < 0:                        # a gate no adapter is offering now
        labels, addrs = labels + [r["when"]], addrs + [r["when"]]
        cur = len(addrs) - 1
    imgui.set_next_item_width(width)
    if imgui.begin_combo("##gate", labels[cur], imgui.ComboFlags_.no_arrow_button):
        for i, lb in enumerate(labels):
            sel, _ = imgui.selectable(lb, i == cur)
            if sel:
                when = {} if addrs[i] is None else {"when": addrs[i]}
                edit(panel, Command("gate", r["target"], {**_route_args(r), **when}),
                     label=f"gate {r['target']}")
        imgui.end_combo()
    if imgui.is_item_hovered():
        ui.tooltip("A switch (a pinch, a pad button) that must be held for this route to act — "
                          "the same movement can then mean two things")


def _reading_of(row: dict | None) -> float | None:
    return None if row is None else row["reading"]


def _targets(panel) -> list[dict]:
    """What a route's target may be: a modulatable param, no alias (the
    ``route`` rule, `surface.picks`). One rule for the target combo, the
    menu's Learn items and Route from ▸ (`ui_graph.route_from_items`)."""
    return offered(panel, "route")


def _scales(panel, target: str | None = None) -> list[dict]:
    """What a row's scale may be: a continuous **meta controller** param
    (an analyzer's drive, `band.<id>.gain`, on the rate routes; the ``scale``
    rule) — a macro scales a route as a depth subscriber, shown on the
    row as a chip, and a patch param is no attenuator a loadable patch could
    carry — less the row's own target: a row scaled by what it pushes
    strobes (the push grows the scale grows the push, then clamps and lets
    go, every frame)."""
    return offered(panel, "scale", but=target) if target is not None else offered(panel, "scale")


def _param_combo(panel, label: str, current: str | None, width: float,
                 candidates, none: str | None = None) -> str | None | bool:
    """A searchable combo over params, grouped: returns the id picked, None
    for the `none` entry, or False when nothing changed. `candidates` is a
    list of the params read's rows (`offered`) or a thunk for one — called
    only while the combo is open, so a closed row reads none."""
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
        pid = p["id"]
        if needle and needle not in pid.lower() and needle not in p["label"].lower():
            continue
        if p["group"] != group:
            group = p["group"]
            ui._micro(p["group_word"] or "misc")
        sel, _ = imgui.selectable(f"{pid}##{pid}", pid == current)
        if imgui.is_item_hovered() and p["tip"]:
            ui.tooltip(p["tip"])
        if sel:
            picked = pid
    imgui.end_combo()
    return picked


def _row(panel, key: tuple[str, str, str, bool], k: int) -> bool | None:
    """One route, laid out as the page's docstring draws it; returns True when the row asked to be deleted,
    None when the routing read has no such route. `key` names the row
    (`graphmodel.row_key`: GRAPH's side pane hands its cable's); what it
    draws is the routing read's (`table_read`). The source combo's list is
    the one GRAPH built for this draw (the state's "sources"), else the read's."""
    r = _route_of(panel, key)
    return None if r is None else _route_row(panel, r, k)


@contextmanager
def _cell(label: str, x: float | None = None) -> Iterator[None]:
    """One labelled control of a cable's row: `label` over what the body
    draws, one group. `x` puts it on the last cell's line, `x` px from the
    left of the row."""
    if x is not None:
        imgui.same_line(x)
    imgui.begin_group()
    try:
        # drawn, not an imgui text: that would sit on the last cell's baseline
        at = imgui.get_cursor_screen_pos()
        imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
        imgui.get_window_draw_list().add_text(at, ui.u32(ui.DIM), label)
        imgui.dummy(imgui.calc_text_size(label))
        imgui.pop_font()
        yield
    finally:
        imgui.end_group()


def _columns() -> tuple[float, float]:
    """A cable's row in two columns: a column's width, and where the second
    starts, as `_cell` takes it."""
    sp = imgui.get_style().item_spacing.x
    w = max((imgui.get_content_region_avail().x - sp) / 2, 1.0)
    return w, imgui.get_cursor_pos_x() + w + sp


def _route_row(panel, r: dict, k: int) -> bool:
    st = _state(panel)
    read = table_read(panel)
    target = r["target"]
    sp = imgui.get_style().item_spacing.x
    imgui.push_id(k)
    # what it joins: on, source, ×, and under them the target
    changed, on = ui.checkbox("##on", r["enabled"])
    if changed:                             # waking a row onto a taken target asks
        edit(panel, Command("enable", target, {**_route_args(r), "on": on}),
             label=f"{'wake' if on else 'sleep'} {target}")
    if imgui.is_item_hovered():
        ui.tooltip("Enabled — a dormant row keeps its settings and owns nothing")
    imgui.same_line()
    sources = st.get("sources") or _sources(panel)
    labels = [lb for _, lb in sources]
    cur = r["at_source"] if st.get("sources") is None else next(
        (i for i, (a, _) in enumerate(sources) if a == r["source"]), r["at_source"])
    imgui.set_next_item_width(-(ui.chip_w("×") + sp))
    if cur < 0 or cur >= len(labels):
        labels, cur = labels + [r["source"]], len(labels)
    if imgui.begin_combo("##src", labels[cur]):
        for i, lb in enumerate(labels):
            sel, _ = imgui.selectable(lb, i == cur)
            if sel and i < len(sources):
                # its subscribers too
                _move_source(panel, r, sources[i][0])
        imgui.end_combo()
    if imgui.is_item_hovered():
        ui.tooltip(f"From {labels[cur]}: what this cable reads")
    imgui.same_line()
    imgui.push_style_color(imgui.Col_.text, ui.DIM)
    kill = ui.chip("×")
    imgui.pop_style_color()
    if imgui.is_item_hovered():
        ui.tooltip("Delete this route")
    with _cell("drives"):
        picked = _param_combo(panel, "##target", target, -1, lambda: _targets(panel))
        hovered = imgui.is_item_hovered()
    if picked:                              # onto a taken target: the referee asks
        _retarget(panel, r, picked)
    if hovered:
        ui.tooltip(f"{target}: no such param — the row is dormant" if not r["exists"]
                   else undriven(target) if not r["modulatable"]
                   else f"{target}: the param this cable moves")
    if r["dormant"] is not None:
        imgui.push_style_color(imgui.Col_.text, ui.DIM)
        imgui.text_wrapped(r["dormant"])
        imgui.pop_style_color()
    # how much, beside the reading and what it makes of the target
    col, x2 = _columns()
    changed, v = _knob(panel, "depth", "amount", r["depth"], -DEPTH_MOD, DEPTH_MOD, "%+.2f",
                       "Amount, signed" + DEPTH_TIP.get(r["op"], DEPTH_TIP["push"]), col, r=AMOUNT_R)
    if changed:
        drag(panel, f"depth.{r['source']}.{target}",
             Command("tune", target, {**_row_args(r), "depth": v}), f"depth {target}")
    with _cell(f"live · {STALE}" if r.get("stale") else "live", x2):
        _live_bar(panel, r)
    if r.get("stale") and imgui.is_item_hovered():
        ui.tooltip(STALE_TIP)
    # how it travels: a turn reads no feel, so has none to pick
    if r["op"] != TURN_OP:
        _feel_cells(panel, r)
    _set_up(panel, r, read["gates"])
    imgui.pop_id()
    return kill


def _knob(panel, key: str, label: str, value: float, lo: float, hi: float, fmt: str, tip: str,
          width: float, *, log: bool = False, dim: bool = False,
          r: float | None = None) -> tuple[bool, float]:
    """One of a cable's amounts, `(changed, value)`: a knob, or where the kit
    is not there the stock slider under its label."""
    tip += "\nctrl-click to type"
    if ui_kit.ready():
        return ui_fields.raw_knob(panel, key, label, value, lo, hi, fmt, tip, width,
                                  log=log, dim=dim, r=r)
    with _cell(label):
        return panel._raw_slider(key, value, lo, hi, fmt, tip, width, log, dim)


def _pick(label: str, names: list[str], cur: int, width: float) -> int | None:
    """A combo of `names`, `cur` the one it reads: the index picked, else None."""
    got = None
    imgui.set_next_item_width(width)
    if imgui.begin_combo(label, names[cur]):
        for i, name in enumerate(names):
            if imgui.selectable(name, i == cur)[0] and i != cur:
                got = i
        imgui.end_combo()
    return got


def _set_up_words(r: dict) -> str:
    """What a row's folded set-up holds that is not as a new route has it, in
    words; "" for nothing."""
    return "  ·  ".join(w for w in (
        "" if r["op"] == "push" else OP_NAMES.get(r["op"], r["op"]),
        f"rest {float(r['rest']):.2f}" if r["op"] == "push" and r["rest"] is not None else "",
        f"× {r['scale']}" if r["scale"] else "",
        *(f"× {mid}" for mid in r["scaled"]),
        f"while {r['when']}" if r["when"] else "") if w)


def _set_up(panel, r: dict, gates: list) -> None:
    """The row's set-up, folded: how it acts, its rest, what scales it and the
    switch it waits for. Shut, a line says what is set in it."""
    target = r["target"]
    folds = _state(panel).setdefault("set_up", {})
    key = (r["source"], target)
    shut = folds.get(key, True)
    if ui_kit.ready():
        if ui_sections.head("cable", SET_UP, shut):
            folds[key] = shut = not shut
    else:
        imgui.set_next_item_open(not shut)
        shut = folds[key] = not imgui.collapsing_header(SET_UP["title"])
    if shut:
        words = _set_up_words(r)
        if words:
            imgui.push_style_color(imgui.Col_.text, ui.DIM)
            imgui.text_wrapped(words)
            imgui.pop_style_color()
        return
    col, x2 = _columns()
    with _cell("acts as"):
        ops = ops_for(r["op"], r["wraps"], r["whole_circle"])
        got = _pick("##op", [OP_NAMES.get(op, op) for op in ops], ops.index(r["op"]), col)
        hovered = imgui.is_item_hovered()
    if got is not None:
        _tune(panel, r, f"op {target}", to_op=ops[got])
    if hovered:
        ui.tooltip("push: amount × (source − rest) added to the base\n"
                   "position: amount × source is the position across the whole\n"
                   "      control, along its curve, while the source is live\n"
                   "turn: the source's change is added to the base and stays;\n"
                   "      shut the gate, move freely, open it: no jump")
    if r["op"] == "push":
        imgui.same_line(x2)
        imgui.begin_group()
        _rest(panel, r, col)
        imgui.end_group()
    for mid in r["scaled"]:                     # read-only: the macro's subscriber
        imgui.text_colored(ui.DIM, f"× {mid}")
        if imgui.is_item_hovered():
            ui.tooltip("A macro's depth subscriber scales this route"
                       "; edited with the macro, not here")
    with _cell("scaled by"):
        scale = _param_combo(panel, "##scale", r["scale"], col if gates else -1,
                             lambda: _scales(panel, target), none="× 1")
        hovered = imgui.is_item_hovered()
    if scale is not False:
        _tune(panel, r, f"scale {target}", scale=scale)
    if hovered:
        ui.tooltip("A meta controller param whose live value multiplies the amount — "
                   "an analyzer's drive on the rate routes. Never the "
                   "row's own target, never a performance param: a macro scales "
                   "a route through its depth subscriber.")
    if gates:
        with _cell("only while", x2):
            _gate_combo(panel, r, gates, col)


def _rest(panel, r: dict, width: float) -> None:
    """A push row's rest, `width` wide: the source's own dimmed, or the
    row's with the chip under it that gives the source's back."""
    target, auto = r["target"], r["rest"] is None
    changed, v = _knob(
        panel, "rest", "rest", r["rest_auto"] if auto else float(r["rest"]), 0.0, 1.0, "%.2f",
        "Rest — the source reading that pushes nothing"
        + (" (the source's own)" if auto else " (this row's own)")
        + "\nturn to set the row's own", width, dim=auto)
    if changed:                                 # turned: the row's own number
        drag(panel, f"rest.{r['source']}.{target}",
             Command("tune", target, {**_row_args(r), "rest": min(max(v, 0.0), 1.0)}), f"rest {target}")
    if auto:
        return
    imgui.push_style_color(imgui.Col_.text, ui.DIM)
    if ui.chip(AUTO):
        _tune(panel, r, f"rest {target}", rest=None)
    imgui.pop_style_color()
    if imgui.is_item_hovered():
        ui.tooltip("Back to the source's own rest")


def ops_for(op: str, wraps: bool, circle: bool) -> list[str]:
    """The ops a row on `op` may be given: a whole-circle lane on a wrapping
    target is a position or a turn, as `row_for` would land it; anything
    else a push or a position. The one it has is always among them."""
    ops = ["position", TURN_OP] if wraps and circle else ["push", "position"]
    return ops if op in ops else [op, *ops]


def feel_as(m: Motion | None, mode: str | None) -> Motion | None:
    """Feel `m` turned to `mode` (None: the source's own), keeping follow's
    knobs; onto spring it lands on the default route feel's knobs (the
    `smooth` spring, `motion.DEFAULT_ROUTE_FEEL`), the spring a new route
    is made with, not the dataclass's bouncier default."""
    if mode is None:
        return None
    m = Motion(mode) if m is None else replace(m, mode=mode)
    if mode == "spring":
        m = replace(m, dur=motion.DEFAULT_ROUTE_FEEL.dur, bounce=motion.DEFAULT_ROUTE_FEEL.bounce)
    return m


def _feel(m: Motion | None) -> dict | None:
    """A feel as ``tune`` takes it."""
    return None if m is None else m.to_json()


def _feel_pick(panel, r: dict, width: float) -> None:
    """Which feel the row has: auto (the source's own), follow, spring, or
    still, which turns even the source's off."""
    m = Motion.from_json(r["feel"])
    mode = None if m is None else m.mode
    modes = list(FEELS)
    got = _pick("##feel", list(FEELS.values()), modes.index(mode) if mode in modes else 0, width)
    if got is not None:
        _tune(panel, r, f"feel {r['target']}", feel=_feel(feel_as(m, modes[got])))
    if imgui.is_item_hovered():
        auto = ("the source's own: " + (r["feel_auto"] or "none")
                + (" (the pad's own feel)" if r["scheme"] == "axis" else ""))
        now = (auto if m is None else
               "still: the reading as it comes" if not m.on else m.describe())
        ui.tooltip("Feel: how the reading travels before it acts\n"
                   "follow  the analyzer's envelope: attack away from rest,\n"
                   "        release back toward it, so a stick let go glides home\n"
                   "spring  a damped spring toward the reading: bounce 0 lands,\n"
                   "        above it overshoots and rings, below it creeps\n"
                   f"now: {now}")


def _feel_cells(panel, r: dict) -> None:
    """The row's feel: which, and for a feel of the row's own (`Motion`)
    its knobs — attack / release, or a spring's preset, time and bounce —
    then its shape and the feel working live beside it (ui_feel)."""
    target = r["target"]
    m = Motion.from_json(r["feel"])
    col, x2 = _columns()
    with _cell("feel"):
        _feel_pick(panel, r, col)
    if m is None or not m.on:
        return
    if m.mode == "follow":
        knobs = (("atk", "attack", 0.0, motion.ATK_MAX, 1000.0, "%.0f ms", False,
                  "Attack: how long it takes to go 63 % of the way away from rest"),
                 ("rel", "release", 0.0, motion.REL_MAX, 1000.0, "%.0f ms", False,
                  "Release: how long it takes to go 63 % of the way back toward rest"))
    else:
        knobs = (("dur", "time", motion.DUR_MIN, motion.DUR_MAX, 1000.0, "%.0f ms", True,
                  ("Time: how long a move feels — short is tight, "
                   "long is lazy")),
                 ("bounce", "bounce", motion.BOUNCE_MIN, motion.BOUNCE_MAX, 100.0, "%.0f %%",
                  False, ("Bounce: 0 arrives fastest with no overshoot,\n"
                          "above 0 overshoots and rings, below 0 creeps")))
        with _cell("spring", x2):
            picked = ui_feel.spring_picker("##spring", m, col)
            if imgui.is_item_hovered():
                ui.tooltip("A named spring, each drawn as its curve — sets the time and "
                           "bounce under it; custom once either is moved off one")
        if picked is not None:
            dur, bounce = motion.SPRINGS[picked]
            m = replace(m, dur=dur, bounce=bounce)
            _tune(panel, r, f"feel {target}", feel=_feel(m))
    for j, (k, label, lo, hi, unit, fmt, log, tip) in enumerate(knobs):
        if j:
            imgui.same_line(x2)
        imgui.begin_group()
        changed, v = _knob(panel, k, label, float(getattr(m, k)) * unit, lo * unit, hi * unit,
                           fmt, tip, col, log=log)
        imgui.end_group()
        if changed:
            m = replace(m, **{k: min(max(v / unit, lo), hi)})
            drag(panel, f"feel.{k}.{r['source']}.{target}",
                 Command("tune", target, {**_row_args(r), "feel": _feel(m)}),
                 f"feel {target}")
    trace = ui_feel.sample(panel, ("route", r["source"], target),
                           r["reading"] if r["enabled"] else None, r["felt"])
    ui_feel.draw(m, trace, imgui.get_content_region_avail().x, FEEL_PLOT_H)


def _live_bar(panel, r: dict) -> None:
    """Source reading (white fill) and target effective norm (red hairline)."""
    u = r["reading"] if r["enabled"] else None
    c = ui_client.of(panel)
    p = c.view(r["target"]) if c is not None and r["exists"] else None
    h = imgui.get_frame_height()
    pos = imgui.get_cursor_screen_pos()
    dl = imgui.get_window_draw_list()
    bar_w = max(imgui.get_content_region_avail().x, 12.0)
    x0, y0, x1, y1 = pos.x, pos.y + 3, pos.x + bar_w, pos.y + h - 3
    dl.add_rect(imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1),
                ui.u32(ui.LINE), 4.0)
    if u is not None:
        w = (x1 - x0 - 2) * min(max(u, 0.0), 1.0)
        dl.add_rect_filled(imgui.ImVec2(x0 + 1, y0 + 1), imgui.ImVec2(x0 + 1 + w, y1 - 1),
                           ui.u32(imgui.ImVec4(0.92, 0.92, 0.92, 0.3 if r.get("stale") else 0.85)), 3.0)
    if p is not None and p.modulated:
        x = x0 + 1 + (x1 - x0 - 2) * p.eff_norm
        dl.add_line(imgui.ImVec2(x, y0), imgui.ImVec2(x, y1), ui.u32(ui.RED), 2.0)
        panel.ghosts += 1
    imgui.dummy(imgui.ImVec2(bar_w, h))
    if imgui.is_item_hovered():
        src = "not live" if u is None else f"{u:.2f}"
        tgt = "—" if p is None else (f"{p.text()} → {p.eff_text()}" if p.modulated
                                     else p.text())
        ui.tooltip(f"source {src}  ·  target {tgt}")


# ---- the head: the loaded patch, the layer, the last learn, the load's notes ----

def _loaded_patch(panel) -> dict | None:
    """The loadable patches' group as the library read says it
    (`ui_loadable._loaded`), while the deck has a loaded patch to show; None
    on a panel without one."""
    said = ui_loadable._loaded(panel)
    return said if said is not None and said["kind"] and said["new"] else None


def _save_as(panel, name: str) -> None:
    ui_loadable._save_as(panel, LOADABLE, name)


def head(panel) -> None:
    """The loaded patch · its dirty dot · the layer up · save · as; then
    the last learn and the last load's notes. The preset strip's own
    save / as (ui_loadable), over the same loadable patch, by the library's
    verbs (``save``, ``save_as``)."""
    st = _state(panel)
    pr = _loaded_patch(panel)
    imgui.push_id("head")
    if pr is None or not ui_loadable._name_field(panel, NAMING, lambda n: _save_as(panel, n)):
        _loadable_line(panel, pr)
    imgui.pop_id()
    _learn_line(panel)
    if st["error"]:
        imgui.text_colored(ui.WARN, st["error"])
    c = ui_client.of(panel)
    lines = c.lines(dirty=False) if c is not None else None
    if lines is not None and lines["error"] and LOADABLE in lines["error"]:
        imgui.text_colored(ui.WARN, lines["error"])     # a loadable patch that would not load
    # the desk rows the last load dropped (an invariant control), on
    # one line so a file full of them never pushes the page off the window
    notes = pr["desk_notes"] if pr is not None else []
    if notes:
        more = f"  (+{len(notes) - 1} more)" if len(notes) > 1 else ""
        imgui.text_colored(ui.WARN, f"desk: {notes[0]}{more}")
        if len(notes) > 1 and imgui.is_item_hovered():
            ui.tooltip("\n".join(notes))
    # what the referee refused from the last loadable patch (one owner per target)
    # and what a migration dropped or moved, until the next edit; a loop no
    # delay breaks: the cable the patch keeps off, while it stands
    said = table_read(panel)["notes"]
    for words in said["dropped"]:
        imgui.text_colored(ui.WARN, f"dropped {words}")
    for note in said["table"]:
        imgui.text_disabled(note)
    for note in said["loops"]:
        imgui.text_colored(ui.WARN, note)


def _loadable_line(panel, pr: dict | None) -> None:
    said = ui_loadable._loaded(panel)       # None: the deck has no library
    cur = pr["current"] if pr is not None else None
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
    glob = desk_lines(panel)["layer"] == "global"
    layer = f"desk layer: {'global' if glob else 'patch'}"
    word = ui_loadable.SAVE_WORD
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
    if said is None:
        imgui.begin_disabled()
        ui.chip(word)
        imgui.end_disabled()
    elif ui_loadable.save_chip(panel, LOADABLE, word, edited, key="head"):
        if said["unsaved"]:                 # never opened from a file: save names it
            ui_loadable._begin_naming(panel, NAMING, "")
        else:
            ui_loadable._send(panel, Command("save", LOADABLE), f"save {LOADABLE}", (LOADABLE,))
    imgui.same_line()
    imgui.begin_disabled(pr is None)
    if ui.chip("as"):
        ui_loadable._begin_naming(panel, NAMING, cur or "")
    imgui.end_disabled()
    if imgui.is_item_hovered():
        ui.tooltip("Save the live state as a new user patch")


def _learn_line(panel) -> None:
    """What the armed learn waits for, or what the last one did — a
    refusal (the global layer, an invariant control) in the warning colour
    — as the Learn's read says it (`PanelClient.learn_state`)."""
    c = ui_client.of(panel)
    said = c.learn_state() if c is not None else None
    if said is None:
        return
    refused, learning, last = said["refused"], said["learning"], said["last"]
    if learning and not (refused and last):
        imgui.text_colored(ui.RED, f"learning {learning} — {panel._learn_hint()}")
    elif last:
        # a refusal leaves the learn armed: the reason, and that it still waits
        still = f" — still learning {learning}" if learning and refused else ""
        imgui.push_style_color(imgui.Col_.text, ui.WARN if refused else ui.FAINT)
        imgui.text_wrapped(f"learn: {last}{still}")
        imgui.pop_style_color()


# ---- the desk: the loaded patch's layer ----

def _control_cell(line: dict, color=None) -> None:
    """The glyph, and Akai's name and the row's source on hover."""
    if color is None:
        imgui.text(line["glyph"])
    else:
        imgui.text_colored(color, line["glyph"])
    if imgui.is_item_hovered():
        ui.tooltip(f"{line['name']}  ·  {line['says']}")


def _column(names: list[str]) -> float:
    """The control column: CONTROL_W, or the widest name and a gap."""
    sp = imgui.get_style().item_spacing.x
    widest = max((imgui.calc_text_size(n).x for n in names), default=0.0)
    return max(CONTROL_W, widest + 2 * sp)


def _desk_targets(panel) -> list[dict]:
    """What a desk row's target may be (the ``desk`` rule, `desk_target`)."""
    return offered(panel, "desk")


def desk(panel) -> None:
    """The patch layer: control · target ▾ · op · ×, a line a row, then a
    dimmed line per loadable patch control this loadable patch leaves dark
    (the desk lines, `surface.desks.lines`)."""
    lines = desk_lines(panel)
    rows, dark = lines["desk"], lines["dark"]
    if lines["away"]:
        imgui.text_colored(ui.RED, ui.fit_text(lines["away"], imgui.get_content_region_avail().x))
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
    col = _column([ln["glyph"] for ln in (*rows, *dark)])
    dead = None
    drawn = 0
    for k, ln in enumerate(rows):                # k: its place unfiltered — the imgui id
        if not _shown(panel, ("desk", k, ln["source"]), control_hay, ln):
            continue
        drawn += 1
        y0 = imgui.get_cursor_screen_pos().y
        imgui.push_id(f"desk{k}")
        _control_cell(ln)
        imgui.same_line(col)
        picked = _param_combo(panel, "##target", ln["target"], -(op_w + ui.chip_w("×") + 2 * sp),
                              lambda: _desk_targets(panel))
        if picked:
            edit(panel, Command("move", ln["target"], {"source": ln["source"], "to_target": picked}),
                 label=f"remap {ln['glyph']}")
        if not ln["exists"] and imgui.is_item_hovered():
            ui.tooltip(f"{ln['target']}: no such param — the control does nothing")
        imgui.same_line()
        imgui.text_disabled(ln["op"])
        ui.flush_right(ui.chip_w("×"))
        imgui.push_style_color(imgui.Col_.text, ui.DIM)
        if ui.chip("×"):
            dead = ln
        imgui.pop_style_color()
        if imgui.is_item_hovered():
            ui.tooltip("Take this control out of the patch — it goes dark")
        imgui.pop_id()
        _mark_line(panel, ln, y0)
    if dead is not None:
        edit(panel, Command("unmap", dead["target"], {"source": dead["source"]}),
             label=f"unmap {dead['glyph']}")
    for ln in dark:
        if not _shown(panel, ("dark", ln["source"]), control_hay, ln, False):
            continue
        drawn += 1
        y0 = imgui.get_cursor_screen_pos().y
        _control_cell(ln, ui.FAINT)
        imgui.same_line(col)
        imgui.text_colored(ui.FAINT, "unmapped — dark")
        _mark_line(panel, ln, y0)
    if not drawn and (rows or dark):
        imgui.text_disabled(NO_MATCH)
    elif not rows:
        imgui.text_disabled("an empty desk — every patch control is dark")


# ---- the macros ----

def base_targets(panel) -> list[dict]:
    """What a base subscriber may set: a persisted, non-alias
    **performance** param — never a meta controller one, which a loadable patch never
    moves (`routing.base_refusal`) — and not a macro (the ``base`` rule)."""
    return offered(panel, "base")


def _route_combo(panel, s: dict, width: float) -> tuple[str, str] | None:
    """The route a depth subscriber scales, over the table's performer rows:
    the (source, target) picked, or None."""
    routes = table_read(panel)["routes"]

    def name(r: dict) -> str:
        return f"{r['words']} → {r['target']}"
    key = list(s["route"])
    cur = next((r for r in routes if [r["source"], r["target"]] == key), None)
    shown = name(cur) if cur is not None else f"{key[0]} → {key[1]} (no route)"
    imgui.set_next_item_width(width)
    picked = None
    if imgui.begin_combo("##route", shown):
        for i, r in enumerate(routes):
            sel, _ = imgui.selectable(f"{name(r)}##r{i}", r is cur)
            if sel:
                picked = (r["source"], r["target"])
        imgui.end_combo()
    return picked


def _sub(panel, mid: str, s: dict, shared: dict[str, list[str]],
         j: int = 0) -> bool:
    """One subscriber line, subscriber `j` of macro `mid` as the routing read
    has it; True when it asked to be removed. An edit is ``edit_sub``, a
    from / to drag one undo step."""
    sp = imgui.get_style().item_spacing.x
    imgui.dummy(imgui.ImVec2(INDENT, 0))
    imgui.same_line()
    base = s["base"]
    others = [m for m in shared.get(base, []) if m != mid] if base is not None else []
    mark = "shared" if others else ""
    right = 2 * SUB_W + ui.chip_w("×") + 3 * sp + (imgui.calc_text_size(mark).x + sp
                                                  if mark else 0.0)
    kind = "depth" if s["route"] is not None else "base"
    imgui.text_disabled(f"{kind:<5}")
    imgui.same_line()
    label = f"subscriber of {mid}"
    if s["route"] is not None:
        route = _route_combo(panel, s, -right)
        if route is not None:
            edit(panel, Command("edit_sub", mid, {"at": j, "route": list(route)}), label=label)
        lo, hi, fmt = -DEPTH_MOD, DEPTH_MOD, "%+.2f"
        tip = "× the route's depth at the macro's 0 / 1 — a range may cross zero"
    else:
        picked = _param_combo(panel, "##base", base, -right, lambda: base_targets(panel))
        if picked:
            edit(panel, Command("edit_sub", mid, {"at": j, "base": picked}), label=label)
        lo, hi, fmt = 0.0, 1.0, "%.2f"
        tip = "the param's fader position at the macro's 0 / 1 — from > to runs the other way"
    imgui.same_line()
    for end, now, cell in (("from", s["lo"], "lo"), ("to", s["hi"], "hi")):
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
            ui.tooltip(f"{base} is set by {', '.join(others)} too — "
                              "the last write wins")
    ui.flush_right(ui.chip_w("×"))
    imgui.push_style_color(imgui.Col_.text, ui.DIM)
    kill = ui.chip("×")
    imgui.pop_style_color()
    if imgui.is_item_hovered():
        ui.tooltip("Remove this subscriber")
    return kill


def macros(panel) -> None:
    """The eight macro knobs, each the panel's compact slider — so Learn,
    "Route a lane here…" and the `base → effective` readout under a
    performer come for free — with its label and its subscribers."""
    read = table_read(panel)
    ms = list(read["macros"])
    if not ms:
        return
    ui._micro("macros")
    if imgui.is_item_hovered():
        ui.tooltip("Knobs that do nothing on their own: a base subscriber sets a "
                          "param as the knob turns, a depth subscriber scales a route")
    shared = read["shared"]
    sp = imgui.get_style().item_spacing.x
    routes = read["routes"]
    drawn = 0
    for k, mid in enumerate(ms):                 # a macro that matches is drawn whole
        if not _shown(panel, ("macro", mid), macro_hay, mid):
            continue
        drawn += 1
        imgui.push_id(f"macro{k}")
        m = read["macros"][mid]
        panel._label_cell(str(k + 1), width=MACRO_LABEL_W)
        imgui.set_next_item_width(MACRO_NAME_W)
        changed, text = ui.input_text_with_hint("##label", "label", m["label"])
        if changed:                     # a burst of typing: one step
            drag(panel, f"label.{mid}", Command("label_macro", mid, {"label": text}),
                 f"label {mid}", linger=LABEL_LINGER)
        imgui.same_line()
        # in a narrow pane the chips go on a row of their own
        chips = ui.chip_w("+ base", "+ depth") + sp
        roomy = imgui.get_content_region_avail().x - chips >= MACRO_SLIDER_MIN
        panel._slider(mid, -chips if roomy else -1)
        if roomy:
            imgui.same_line()
        if ui.chip("+ base"):           # from where the param sits to its fader's end
            base = BASE_FIRST if _label(panel, BASE_FIRST) else base_targets(panel)[0]["id"]
            edit(panel, Command("add_sub", mid, {"base": base}),
                 label=f"base subscriber of {mid}")
        if imgui.is_item_hovered():
            ui.tooltip("A param whose base this knob sets")
        imgui.same_line()
        imgui.begin_disabled(not routes)
        if ui.chip("+ depth"):
            r = routes[0]
            edit(panel, Command("add_sub", mid, {"route": [r["source"], r["target"]], "lo": 0.0,
                                                 "hi": 1.0}),
                 label=f"depth subscriber of {mid}")
        imgui.end_disabled()
        if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
            ui.tooltip("A route whose depth this knob scales" if routes
                              else "no routes to scale")
        dead = None
        for j, s in enumerate(m["subs"]):
            imgui.push_id(j)
            if _sub(panel, mid, s, shared, j):
                dead = j
            imgui.pop_id()
        if dead is not None:
            edit(panel, Command("remove_sub", mid, {"at": dead}),
                 label=f"delete subscriber of {m['label'] or mid}")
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


def mod_hay(panel, m: dict) -> tuple[str, ...]:
    """What the filter searches on a modifier: its id, kind and inputs."""
    return (m["id"], f"mod {m['n']}", m["kind"], *m["inputs"])


def modifier_sources(panel, mid: str | None = None) -> list[tuple[str, str]]:
    """(address, label) an input may read: every route source and every
    modifier's output lane but `mid`'s own — a modifier reading itself is a
    loop (refused when no delay is in it)."""
    read = table_read(panel)
    own = next((m["address"] for m in read["modifiers"] if m["id"] == mid), None)
    return [(a, lb) for a, lb in read["mod_sources"] if a != own]


def add_modifier(panel, kind: str, inputs=(), **params: float) -> ui_client.Asked:
    """"+ modifier": a new `kind` node into the loaded patch, its params
    declared (``add_modifier``); one undo step. What comes of it (`edit`):
    the verb's result, the new modifier's ``id``."""
    return edit(panel, Command("add_modifier", kind, {"inputs": list(inputs),
                                                      "params": dict(params)}),
                label=f"add modifier {kind}")


def set_modifier_input(panel, mid: str, k: int, source: str) -> ui_client.Asked:
    """Input `k` of modifier `mid` reads `source` from now on: the
    modifier replaced whole, its params at their bases (``modifier_input``),
    one undo step."""
    return edit(panel, Command("modifier_input", mid, {"at": k, **({"source": source} if source else {})}),
                label=f"modifier input {mid}")


def remove_modifier(panel, mid: str) -> ui_client.Asked:
    """The ×: the modifier and its params go, what fed it wired on to
    what it fed (``remove_modifier``). One undo step, with the library's
    marks (the modifier may be a GRAPH group's member; the table settles
    the group, the undo puts the member back)."""
    return edit(panel, Command("remove_modifier", mid), label=f"delete modifier {mid}")


def _modifier(panel, mid: str) -> dict | None:
    return _first(panel, lambda read: next((m for m in read["modifiers"] if m["id"] == mid),
                                           None))


def _input_combo(panel, m: dict, k: int, srcs: list[tuple[str, str]], width: float) -> None:
    addrs = [a for a, _ in srcs]
    labels = [lb for _, lb in srcs]
    cur = m["at_inputs"][k]
    shown = labels[cur] if cur >= 0 else (m["inputs"][k] or "pick a source")
    imgui.set_next_item_width(width)
    if imgui.begin_combo(f"##in{k}", shown):
        for i, lb in enumerate(labels):
            sel, _ = imgui.selectable(f"{lb}##{i}", i == cur)
            if sel and i != cur:                # the one it reads: nothing to change
                set_modifier_input(panel, m["id"], k, addrs[i])
        imgui.end_combo()
    if imgui.is_item_hovered():
        ui.tooltip("What this modifier reads — an analyzer lane, a device's lane, "
                          "an LFO, or another modifier's output")


def _mod_bar(m: dict) -> None:
    """The live output: a filled bar and its number; "dormant" while an
    input is not live."""
    u = m["output"]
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
        ui.tooltip(f"{m['address']}: what a route on this modifier reads"
                          + (" — a trigger, 1 while it fires" if m["out"] == "trigger" else ""))


def modifiers(panel) -> None:
    """The MODIFIERS strip: "+ modifier" with its kind, then each modifier
    — its inputs, its params, its live output, ×. A route reads one by
    picking ``mod <n>`` in its source combo."""
    st = _state(panel)
    st.setdefault("mod_kind", "smooth")
    ui._micro("modifiers")
    if imgui.is_item_hovered():
        ui.tooltip("Nodes between a source and a route: curve, scale, smooth, "
                          "combine two, a threshold that fires, a one-frame delay, "
                          "keys: a value for each key of the keyboard")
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
    mods = table_read(panel)["modifiers"]
    if not mods:
        imgui.text_disabled("no modifiers — routes read their sources as they are")
        return
    dead = None
    drawn = 0
    for m in mods:
        if not _shown(panel, ("mod", m["id"]), mod_hay, m):
            continue
        drawn += 1
        if _modifier_block(panel, m):
            dead = m["id"]
        imgui.separator()
    if dead is not None:
        remove_modifier(panel, dead)
    if not drawn:
        imgui.text_disabled(NO_MATCH)


def modifier_block(panel, mid: str, stacked: bool = False) -> bool:
    """One modifier's editor — its kind, its inputs (`_input_combo`), its
    live output, ×, its params as the panel's own widgets — the strip's
    block, and the GRAPH page's side pane for a selected
    modifier node, `stacked`: each input on a line of its own and each
    param under it, for a narrow column. `mid` names it (GRAPH hands its
    node's id); what it draws is the routing read's. True when its × was
    clicked (the caller removes it); False for no such modifier."""
    got = _modifier(panel, mid)
    return False if got is None else _modifier_block(panel, got, stacked)


def _modifier_block(panel, m: dict, stacked: bool = False) -> bool:
    sp = imgui.get_style().item_spacing.x
    dead = False
    imgui.push_id(f"mod{m['id']}")
    panel._label_cell(f"mod {m['n']}", width=MOD_ID_W)
    imgui.text_colored(ui.DIM, m["kind"])
    srcs = modifier_sources(panel, m["id"])
    ins = m["inputs"]
    if stacked and m["kind"] != "keys":             # (the wheel's hub says a keys one's)
        imgui.same_line()
        _mod_bar(m)
    for k in range(len(ins)):
        if stacked:
            imgui.text_disabled(f"in {k + 1}" if len(ins) > 1 else "in")
            imgui.same_line(MOD_STACK_W)
            _input_combo(panel, m, k, srcs, -1.0)
            continue
        imgui.same_line()
        _input_combo(panel, m, k, srcs, MOD_IN_W)
    if stacked:
        wheel = m["kind"] == "keys"
        if wheel:
            ui_keywheel.draw(panel, m)
            ui_keywheel.settings(panel, m)
        for s in () if wheel else m["params"]:
            if s["kind"] == "toggle":
                panel._check(s["pid"], s["label"])
                continue
            imgui.text_disabled(s["label"])
            imgui.same_line(MOD_STACK_W)
            if s["kind"] == "enum":
                panel._combo(s["pid"], -1.0)
            else:
                panel._slider(s["pid"], -1.0)
        if m["feel"] is not None:               # a smooth's feel working live (ui_feel)
            trace = ui_feel.sample(panel, ("mod", m["id"]), m["input"], m["output"])
            ui_feel.draw(Motion.from_json(m["feel"]), trace, imgui.get_content_region_avail().x,
                         SMOOTH_PLOT_H)
        imgui.push_style_color(imgui.Col_.text, ui.DIM)
        dead = ui.chip("× remove")
        imgui.pop_style_color()
        if imgui.is_item_hovered():
            ui.tooltip("Remove this modifier — what fed it is wired straight on to what it fed")
        imgui.pop_id()
        return dead
    imgui.same_line()
    _mod_bar(m)
    ui.flush_right(ui.chip_w("×"))
    imgui.push_style_color(imgui.Col_.text, ui.DIM)
    if ui.chip("×"):
        dead = True
    imgui.pop_style_color()
    if imgui.is_item_hovered():
        ui.tooltip("Remove this modifier — what fed it is wired straight on to what it fed")
    specs = m["params"]
    if specs:
        imgui.dummy(imgui.ImVec2(MOD_ID_W, 0))
        width = (imgui.get_content_region_avail().x - MOD_ID_W) / len(specs) - sp
        for s in specs:
            imgui.same_line()
            if s["kind"] == "toggle":
                panel._check(s["pid"], s["label"])
            elif s["kind"] == "enum":
                panel._combo(s["pid"], width)
            else:
                panel._slider(s["pid"], width)
    imgui.pop_id()
    return dead


# ---- the meta controller's rows, read-only ----

def meta_rows(panel) -> None:
    """The invariant and global-layer MIDI rows: meta.desk's, shown so a
    loadable patch mapping one of them (dropped at load, in the head's notes) can
    be seen; never learned or edited here."""
    lines = desk_lines(panel)
    inv, glob = lines["invariant"], lines["global"]
    _heading("meta controller", "its own rows — edit them in machine.json, meta.desk")
    col = _column([ln["glyph"] for ln in (*inv, *glob)])
    had = bool(inv or glob)
    inv, glob = ([ln for ln in rows
                  if _shown(panel, ("meta", ln["layer"], ln["source"], ln["target"]),
                            control_hay, ln)]
                 for rows in (inv, glob))
    if had and not (inv or glob):
        imgui.text_disabled(NO_MATCH)
    for title, rows in (("invariant · both layers", inv), ("global layer · SHIFT on", glob)):
        if not rows:
            continue
        imgui.text_colored(ui.DIM, title)
        for ln in rows:
            y0 = imgui.get_cursor_screen_pos().y
            _control_cell(ln, ui.FAINT)
            imgui.same_line(col)
            op = ln["op"]
            imgui.text_colored(ui.FAINT, ln["target"] + ("" if op in ("abs", "toggle") else f"  {op}"))
            _mark_line(panel, ln, y0)


# ---- the sinks ----

def sink_hay(panel, s: dict) -> tuple[str, ...]:
    """What the filter searches on a sink row: its source, the param's
    label, its port and the row's words."""
    pid = s["source"].partition(":")[2] if s["scheme"] == "param" else None
    return (s["source"], s["target"], _label(panel, pid) if pid else "", s["words"])


def _sinks_shown(panel, rows: list[dict]) -> list[int]:
    """The places of the sink rows the filter leaves."""
    return [k for k in range(len(rows))
            if _shown(panel, ("sink", rows[k]["source"], rows[k]["target"]), sink_hay,
                      rows[k])]


def sinks(panel) -> None:
    """The sink rows: what goes *out* — a param's effective value or a
    lane to a sink port (``param:shape.1.bright → bridge:3``), the meta controller's
    (meta.desk; sinks are meta controller). A row's checkbox (``enable``)
    and its × (``unroute``) write the file now, a step on the meta
    controller's stack; a new one comes from a param's right-click → Learn sink ▸."""
    rows = table_read(panel)["sinks"]
    _heading("sinks", "the meta controller's — out to a sink · right-click a param: Learn sink")
    if not rows:
        imgui.text_disabled("nothing goes out")
        return
    shown = _sinks_shown(panel, rows)
    if not shown:
        imgui.text_disabled(NO_MATCH)
    for k in range(len(rows)):
        if k not in shown:
            continue
        row = rows[k]
        imgui.push_id(f"sink{k}")
        changed, on = ui.checkbox("##on", row["enabled"])
        if changed:
            edit(panel, Command("enable", row["target"], {"source": row["source"], "on": on}),
                 label=f"{'send' if on else 'hold'} {row['target']}")
        imgui.same_line()
        (imgui.text if row["enabled"] else imgui.text_disabled)(row["words"])
        imgui.same_line()
        if ui.chip("×"):
            edit(panel, Command("unroute", row["target"], {"source": row["source"]}),
                 label=f"stop {row['source']} → {row['target']}")
        if imgui.is_item_hovered():
            ui.tooltip("Stop sending this — saved now")
        imgui.pop_id()


# ---- the listening tags, and the inputs they match against ----

LISTEN_TO = "Listen to"                 # the param menu's submenu
PIN_WORDS, UNLISTEN_WORDS = "Pin as a route", "Stop listening"
TO_W = 120.0                            # a tag's combo
INPUT_W = 64.0                          # an input's name
ITSELF = "auto"                         # an input that fills itself
LISTEN_STATE = {"held": "a route has it", "waiting": "nothing yet"}


def listen(panel, pid: str, to: str) -> ui_client.Asked:
    """Param `pid` listens to `to` (``listen``)."""
    return edit(panel, Command("listen", pid, {"to": to}), label=f"listen {pid}")


def unlisten(panel, pid: str) -> ui_client.Asked:
    return edit(panel, Command("unlisten", pid), label=f"stop listening {pid}")


def pin(panel, pid: str) -> ui_client.Asked:
    """What `pid`'s tag matched, made a route of the patch (``pin``)."""
    return edit(panel, Command("pin", pid), label=f"pin {pid}")


def listen_menu(panel, p, m) -> None:
    """Describe "Listen to ▸" for the real param `p` in the open param menu
    (`ui_menu.Menu`): what a tag may take, the one it has checked, a kind to a
    run; and, on a param that listens, pin and stop. Nothing on a param no
    route may drive."""
    c = ui_client.of(panel)
    choices = table_read(panel)["listen_to"]
    if c is None or not choices or not route_target(p):
        return
    now = c.rows(p.id).get("listens")
    with m.sub(LISTEN_TO):
        kind = None
        for to, words in choices:
            if kind not in (None, to.partition(":")[0]):
                m.sep()
            kind = to.partition(":")[0]
            on = now is not None and now["to"] == to
            m.item(words, None if on else (lambda to=to: listen(panel, p.id, to)),
                   id=f"listen.{to}", checked=on)
        if now is not None:
            m.sep()
            if now["state"] == "matched":
                m.item(PIN_WORDS, lambda: pin(panel, p.id))
            m.item(UNLISTEN_WORDS, lambda: unlisten(panel, p.id))


def listen_hay(panel, r: dict) -> tuple[str, ...]:
    return (r["param"], r["label"], r["words"], r["source"] or "", r["source_words"])


def input_hay(panel, i: dict) -> tuple[str, ...]:
    return (i["label"], i["kind"], i["source"] or "", i["source_words"])


def listening(panel) -> None:
    """The loaded patch's listening tags: each its param, what it listens to
    (a pick changes it), the depth, and what it matched on this Mac — or that
    a route has the param, or that nothing answers yet. Pin makes the match a
    route; × takes the tag off."""
    read = table_read(panel)
    _heading("listening", "the patch's — right-click a param: Listen to")
    rows = [r for r in read["listens"]
            if _shown(panel, ("listen", r["param"]), listen_hay, r)]
    if not read["listens"]:
        imgui.text_disabled("nothing listens")
    elif not rows:
        imgui.text_disabled(NO_MATCH)
    for r in rows:
        imgui.push_id(f"listen.{r['param']}")
        _listen_row(panel, r, read["listen_to"])
        imgui.pop_id()


def _listen_row(panel, r: dict, choices: list) -> None:
    """A tag's row: its amount at the left; its param with Pin and ×, what it
    listens to and what that matched beside it."""
    pid, sp = r["param"], imgui.get_style().item_spacing.x
    at, kit = imgui.get_cursor_screen_pos(), ui_kit.ready()
    knob = 2 * (ui.KNOB_R + ui.KNOB_MARGIN)
    if kit:
        imgui.indent(knob + sp)         # (a group would shift `ui.flush_right` by its own start)
    chips = ui.chip_w("Pin", "×") + sp
    name = r["label"] if r["exists"] else f"{pid} (no such param)"
    room = imgui.get_content_region_avail().x - chips - sp
    (imgui.text if r["state"] == "matched" else imgui.text_disabled)(ui.fit_text(name, room))
    if imgui.is_item_hovered():
        ui.tooltip(pid)
    imgui.same_line()
    ui.flush_right(chips)
    imgui.begin_disabled(r["state"] != "matched")
    if ui.chip("Pin"):
        pin(panel, pid)
    imgui.end_disabled()
    if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip("Make this match a route of the patch: it stays the same on every Mac")
    imgui.same_line()
    if ui.chip("×"):
        unlisten(panel, pid)
    if imgui.is_item_hovered():
        ui.tooltip("Stop listening")
    imgui.set_next_item_width(TO_W)
    if imgui.begin_combo("##to", r["words"], imgui.ComboFlags_.no_arrow_button):
        for to, words in choices:
            sel, _ = imgui.selectable(words, to == r["to"])
            if sel and to != r["to"]:
                listen(panel, pid, to)
        imgui.end_combo()
    if kit:                             # over the combo: a typed amount's field reaches across it
        under = imgui.get_cursor_screen_pos()
        imgui.set_cursor_screen_pos(at)
    else:
        imgui.same_line()
    tip = "Amount, signed" + DEPTH_TIP.get(r["op"], DEPTH_TIP["push"])
    span = (r["depth"], -DEPTH_MOD, DEPTH_MOD, "%+.2f")
    changed, v = (_knob(panel, "depth", "amount", *span, tip, knob) if kit
                  else panel._raw_slider("depth", *span, tip + "\nctrl-click to type"))
    if changed:
        drag(panel, f"listen.{pid}", Command("listen", pid, {"depth": v}), f"depth {pid}")
    if kit:
        imgui.set_cursor_screen_pos(under)
    said = LISTEN_STATE.get(r["state"]) or r["source_words"]
    imgui.text_disabled(ui.fit_text(f"→ {said}", imgui.get_content_region_avail().x))
    if kit:
        imgui.unindent(knob + sp)


def inputs(panel) -> None:
    """The named inputs the tags match against, the meta controller's: each
    with what it reads, which fills itself (`ITSELF`) until a person points it
    at a source, for every patch on this Mac."""
    read = table_read(panel)
    _heading("inputs", "the meta controller's — what the tags find on this Mac")
    if ui.chip("Rematch"):
        edit(panel, Command("rematch"), label="rematch")
    if imgui.is_item_hovered():
        ui.tooltip("Fill the inputs again from the analyzer connected now")
    rows = [i for i in read["inputs"] if _shown(panel, ("input", i["id"]), input_hay, i)]
    if not rows:
        imgui.text_disabled(NO_MATCH if read["inputs"] else "none")
    for i in rows:
        imgui.push_id(f"input.{i['id']}")
        panel._label_cell(i["label"], width=INPUT_W)
        imgui.set_next_item_width(-1)
        said = i["source_words"] if i["pointed"] else f"{ITSELF}: {i['source_words']}"
        if imgui.begin_combo("##source", said, imgui.ComboFlags_.no_arrow_button):
            if imgui.selectable(ITSELF, not i["pointed"])[0] and i["pointed"]:
                _point(panel, i["id"], None)
            for k, (addr, words) in enumerate(read["point_to"]):
                on = i["pointed"] and k == i["at"]
                if imgui.selectable(f"{words}##{addr}", on)[0] and not on:
                    _point(panel, i["id"], addr)
            imgui.end_combo()
        imgui.pop_id()


def _point(panel, ident: str, source: str | None) -> ui_client.Asked:
    args = {} if source is None else {"source": source}
    return edit(panel, Command("point_input", ident, args), label=f"input {ident}")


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
    ui._micro("routing")
    if not table_read(panel)["router"]:
        imgui.separator()
        imgui.text_disabled("no router attached")
        return
    head(panel)
    imgui.separator()
    _pick_row(panel)            # the picked desk control: `_mark_line` frames and scrolls to it
    st = _state(panel)
    if st["find"].strip():                      # filtered: say so, in red
        n, m = found(panel)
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
    # the desk, the macros, the meta controller, the sinks and the listening
    # tags scroll together if they must; the head and the pointer stay put
    if imgui.begin_child("##routes", imgui.ImVec2(0, 0)):
        # a child does not inherit its parent's wrap: a long target wraps at this one's edge
        imgui.push_text_wrap_pos(0.0)
        desk(panel)
        imgui.separator()
        macros(panel)
        imgui.separator()
        meta_rows(panel)
        imgui.separator()
        sinks(panel)
        imgui.separator()
        listening(panel)
        imgui.separator()
        inputs(panel)
        imgui.pop_text_wrap_pos()
        # every line is drawn: a control with no line (dark on the global
        # layer) has nothing to scroll to
        st["goto"] = None
    imgui.end_child()
