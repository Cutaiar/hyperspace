"""The ribbon along the foot of the page: everything there is to drive a param
with, always in the same place, to drag onto one.

One row, `HEIGHT` tall: each analyzer's name and six squares, one per named
audio input in the inputs' order; the clock's beat and bar; a wave per LFO;
and at the right a chip per controller. A square is its colour and its level
and nothing else: what it is, is said on hover and beside the pointer while it
is dragged.

**A colour is an input** (`COLOURS`), on every analyzer and wherever the panel
says what moves a param (`Panel._mod_dot`, a cable on GRAPH): silver is a
modulator or the clock, red a player.

**A drag** (`holding`) carries a cell or a controller. Let go over a param's
widget, or its row on GRAPH, a cell drives it (the ``drive`` verb: in place of
what moved it, one undo step). A controller let go over a param arms a learn
only that controller completes; over a node it goes into node mode there. A
press let go where it began picks the cell up instead: the next click on
a param or a node is the drop, so nothing needs a drag, and a section can be
opened or scrolled on the way. Esc, or a click on the cell again, lets go.

While something is held the page is drawn as it is for a picked desk control
(`Panel._picking`): no widget takes the click, and each param's own hook
(`Panel._ctx_pick`) says it is under the pointer (`over_param`). GRAPH says it
of its rows and nodes (`over_canvas`), by their place, since the node editor
hears no hover while the ribbon's button is down. The ribbon is drawn after
the page, so what was found this frame is what a release this frame lands on.

The read is `PanelClient.automators`; the levels are the lanes' own feeds
(``lane@<id>:*``). What is held and which analyzers show are the panel's own,
in no file."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from imgui_bundle import imgui

from . import learnspec, ui, ui_client, ui_routing
from .surface import Command

HEIGHT = 36.0           # the row, px
CELL_W, CELL_H = 22.0, 24.0
WAVE_W = 40.0
CHIP_W = 38.0           # a controller's chip
GAP, GROUP_GAP = 3.0, 22.0
PAD = 14.0
ROUND = 4.0
NAME_MAX = 96.0         # the most of an analyzer's name shown, px
DRAG_PX = 5.0           # a press that moves this far is a drag, not a pick-up
GROUND = 0.22           # a square's own colour behind its level

SILVER = (0.84, 0.85, 0.88)
RED = (1.0, 43 / 255, 43 / 255)
# a named input's colour; a modulator's (`mod`) and a player's (`you`)
COLOURS: dict[str, tuple[float, float, float]] = {
    "sub": (0.61, 0.51, 1.0), "bass": (0.30, 0.61, 1.0), "lowmid": (0.15, 0.80, 0.84),
    "mid": (0.21, 0.86, 0.49), "upper": (1.0, 0.88, 0.24), "air": (1.0, 0.61, 0.90),
    "beat": SILVER, "bar": SILVER, "mod": SILVER, "you": RED}
LABELS = {"lowmid": "low mid"}      # an input's word, where it is not its id
KINDS = ("midi", "gamepad", "hands")    # the devices with a chip: what a hand is on
NODE_KINDS = ("midi", "gamepad")        # … and those with a node mode
NO_NODE_MODE = "{name} has no node mode"


@dataclass(frozen=True)
class Held:
    """What is held: its `words` and `colour`; a cell's `args` for the
    ``drive`` verb, or a controller's `role` and `kind`."""

    key: str
    words: str
    colour: tuple[float, float, float]
    args: tuple[tuple[str, str], ...] = ()
    role: str = ""
    kind: str = ""


def _state(panel) -> dict[str, Any]:
    return panel.__dict__.setdefault("_ribbon", {
        "held": None,       # the `Held` in hand
        "press": None,      # (its Held, where the press began), the button still down
        "from": None,       # where the held cell is, for the line to the pointer
        "pid": None, "node": None, "why": "",   # what is under the pointer this frame
        "first": None})     # the analyzer picked from the ones with no room


def holding(panel) -> bool:
    """Is a cell or a controller in hand?"""
    return _state(panel)["held"] is not None


def let_go(panel) -> None:
    st = _state(panel)
    st["held"] = st["press"] = None


def colour_of(panel, pid: str) -> tuple[float, float, float]:
    """The colour of what moves `pid` now; red for a source nothing names."""
    c = ui_client.of(panel)
    got = c.automators() if c is not None else None
    return COLOURS.get(((got or {}).get("driven") or {}).get(pid, ""), RED)


def ink(panel, p) -> imgui.ImVec4:
    """The colour of what moves the modulated param `p`, for its readout and dot."""
    r, g, b = colour_of(panel, panel._real_id(p))
    return imgui.ImVec4(r, g, b, 1.0)


def ghost(panel, p) -> imgui.ImVec4:
    """The colour of the mark where `p` is now: a named input's, else white,
    which a player's red would not be told from on the track's own."""
    rgb = cable_colour(panel, panel._real_id(p))
    return ui.GHOST if rgb is None else imgui.ImVec4(rgb[0], rgb[1], rgb[2], ui.GHOST.w)


def cable_colour(panel, pid: str) -> tuple[float, float, float] | None:
    """The colour of the named input that moves `pid`, for its cable on GRAPH;
    None for anything else, which keeps its cable's own."""
    c = ui_client.of(panel)
    got = c.automators() if c is not None else None
    kind = got["driven"].get(pid) if got is not None else None
    return COLOURS.get(kind) if kind not in ("mod", "you", None) else None


def _rgba(rgb: tuple[float, float, float], a: float = 1.0) -> int:
    r, g, b = rgb
    return ui.u32(imgui.ImVec4(r, g, b, a))


# ---- what is under the pointer ----

def _takes(panel, view, held: Held) -> bool:
    """Can `held` go on the param `view`?"""
    if held.kind == "midi":
        return panel._desk_target(view)
    if held.kind == "gamepad":
        return ui_routing.pad_target(view)
    return ui_routing.route_target(view)


def over_param(panel, a, label: bool = False) -> None:
    """The item just drawn stands for param `a`: outlined where what is held
    can go on it (its row's `label` only under the pointer), and the drop's
    target while the pointer is over it."""
    st = _state(panel)
    held = st["held"]
    v = panel._view_of(a)
    v = panel._real_view(v) if v is not None else None
    if held is None or v is None or not _takes(panel, v, held):
        return
    lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    flags = (imgui.HoveredFlags_.allow_when_disabled
             | imgui.HoveredFlags_.allow_when_blocked_by_active_item)
    hot = imgui.is_item_hovered(flags)
    if hot:
        st["pid"], st["label"] = v.id, v.label or v.id
    elif label:
        return
    imgui.get_window_draw_list().add_rect(
        imgui.ImVec2(lo.x - 2, lo.y - 2), imgui.ImVec2(hi.x + 2, hi.y + 2),
        _rgba(held.colour, 1.0 if hot else 0.35), ROUND + 2, 2.0 if hot else 1.0)


def over_canvas(panel, at: tuple[float, float], rows: list, nodes: list) -> tuple | None:
    """GRAPH's word for the pointer at canvas point `at`: `rows`, each (param
    id, its node, its box), and `nodes`, each (node id, its label, its box), as
    drawn. A controller lands on a row only where its node is selected, else on
    the node. The box it would land on, for the page to outline, or None."""
    st = _state(panel)
    held = st["held"]
    if held is None:
        return None

    def inside(box) -> bool:
        return box[0] <= at[0] <= box[2] and box[1] <= at[1] <= box[3]
    sel = getattr(panel, "graph_selected", None)
    for pid, nid, box in reversed(rows):
        if not inside(box) or (held.role and nid != sel):
            continue
        v = panel._view_of(pid)
        v = panel._real_view(v) if v is not None else None
        if v is not None and _takes(panel, v, held):
            st["pid"], st["label"] = v.id, v.label or v.id
            return box
    if held.role:
        for nid, label, box in reversed(nodes):
            if inside(box):
                st["node"], st["label"], st["why"] = nid, label, _node_refusal(panel, held, nid)
                return None if st["why"] else box
    return None


def _node_refusal(panel, held: Held, nid: str) -> str:
    """Why the controller held may not enter node mode on `nid`, "" where it may."""
    if held.kind not in NODE_KINDS:
        return NO_NODE_MODE.format(name=held.words)
    c = ui_client.of(panel)
    got = c.node_mode(nid) if c is not None else None
    if got is None or not got["pointable"]:
        return "node mode cannot go on this node"
    here = next((h for h in got["controllers"] if h["role"] == held.role), None)
    return f"{held.words} is not its player's first" if here is None else here["refusal"] or ""


# ---- the drop ----

def drop(panel) -> bool:
    """What is held lands on what is under the pointer; False over nothing."""
    st = _state(panel)
    held, pid, nid = st["held"], st["pid"], st["node"]
    c = ui_client.of(panel)
    if held is None or c is None or (pid is None and nid is None):
        return False
    if pid is None:
        from . import ui_graph
        if st["why"]:
            c.warn(st["why"])
        else:
            ui_graph.enter_node_mode(panel, held.role, nid)
        return True
    if held.role:
        panel._arm(pid, learnspec.ONLY + held.role)
        return True
    label = st["label"]

    def heard(reply) -> None:
        if not reply.ok:
            c.warn(reply.refusal.words if reply.refusal is not None else "")
            return
        went = (reply.results[0] if reply.results else {}).get("said", "")
        c.note(f"{label} follows {held.words}" + (f", {went}" if went else ""))
    c.send(Command("drive", pid, dict(held.args)), label=f"{label} follows {held.words}", heard=heard)
    return True


def _settle(panel, on_ribbon: bool) -> None:
    """The mouse and Esc, once what is under the pointer is known: a press that
    moved becomes a drag, one that did not a pick-up, and a release or the
    next click the drop."""
    st = _state(panel)
    press = st["press"]
    mouse = imgui.get_mouse_pos()
    if imgui.is_key_pressed(imgui.Key.escape, False):
        let_go(panel)
        return
    if press is not None:
        held, at = press
        if st["held"] is None and max(abs(mouse.x - at[0]), abs(mouse.y - at[1])) > DRAG_PX:
            st["held"], st["from"] = held, at
        if not imgui.is_mouse_down(0):
            st["press"] = None
            if st["held"] is not None:      # a drag's end
                drop(panel)
                st["held"] = None
            elif st.pop("again", None) != held.key:
                st["held"], st["from"] = held, at       # picked up: the next click is the drop
    elif (st["held"] is not None and imgui.is_mouse_clicked(0) and not on_ribbon
          and drop(panel)):
        st["held"] = None


# ---- the row ----

def _press(panel, held: Held, size: tuple[float, float]) -> tuple[Any, Any, bool]:
    """The button a cell is, at the cursor: (its two corners, whether it is lit)."""
    st = _state(panel)
    imgui.set_cursor_pos_y((HEIGHT - CELL_H) / 2)      # (a line's first item would set its own)
    imgui.invisible_button(f"##ribbon.{held.key}", imgui.ImVec2(*size))
    lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    if imgui.is_item_activated():
        now = st["held"]
        st["again"] = now.key if now is not None else None     # a click on what is held puts it back
        st["held"] = None
        st["press"] = (held, ((lo.x + hi.x) / 2, (lo.y + hi.y) / 2))
    hot = imgui.is_item_hovered()
    if hot and st["held"] is None:
        ui.tooltip(held.words)
    now = st["held"] or (st["press"][0] if st["press"] else None)
    return lo, hi, hot or (now is not None and now.key == held.key)


def _frame(dl, lo, hi, rgb, lit: bool, used: bool) -> None:
    dl.add_rect(lo, hi, _rgba(rgb if lit else (1.0, 1.0, 1.0), 1.0 if lit else 0.45 if used else 0.0),
                ROUND, 1.5 if lit else 1.0)


def _cell(panel, held: Held, level: float, used: bool) -> None:
    lo, hi, lit = _press(panel, held, (CELL_W, CELL_H))
    dl = imgui.get_window_draw_list()
    dl.add_rect_filled(lo, hi, _rgba(held.colour, GROUND), ROUND)
    top = hi.y - (hi.y - lo.y) * min(max(level, 0.0), 1.0)
    if hi.y - top >= 1.0:
        dl.push_clip_rect(imgui.ImVec2(lo.x, top), hi, True)
        dl.add_rect_filled(lo, hi, _rgba(held.colour), ROUND)
        dl.pop_clip_rect()
    _frame(dl, lo, hi, held.colour, lit, used)


def _wave(panel, held: Held, lfo: dict, used: bool) -> None:
    lo, hi, lit = _press(panel, held, (WAVE_W, CELL_H))
    dl = imgui.get_window_draw_list()
    dl.add_rect_filled(lo, hi, _rgba(SILVER, 0.10), ROUND)
    wave, w, h = lfo["wave"], hi.x - lo.x - 8.0, hi.y - lo.y - 8.0
    n = max(len(wave) - 1, 1)

    def at(k: float) -> imgui.ImVec2:
        i = min(int(k), n - 1) if n else 0
        y = wave[i] + (wave[min(i + 1, n)] - wave[i]) * (k - i)
        return imgui.ImVec2(lo.x + 4.0 + w * k / n, lo.y + 4.0 + h * (0.5 - 0.5 * y))
    dl.add_polyline([at(k) for k in range(n + 1)], _rgba(SILVER), 1.5, 0)
    dl.add_circle_filled(at(min(max(lfo["x"], 0.0), 1.0) * n), 3.0, _rgba((1.0, 1.0, 1.0)))
    _frame(dl, lo, hi, SILVER, lit, used)


def _lfo(v: dict) -> Held:
    return Held(v["id"], v["label"], SILVER, (("source", v["source"]),))


def _levels(client, scheme: str) -> list[float]:
    got = client.entry(f"{scheme}:*")
    return [float(v) for v in (got or {}).get("values") or []]


def _name(text: str, width: float) -> None:
    imgui.set_cursor_pos_y((HEIGHT - imgui.get_text_line_height()) / 2)
    imgui.text_colored(ui.DIM, ui.fit_text(text, width))
    if imgui.is_item_hovered() and imgui.calc_text_size(text).x > width:
        ui.tooltip(text)
    imgui.same_line(0.0, 8.0)


def _cells(panel, client, cells: list[dict], who: str, used: set[str]) -> None:
    levels: dict[str, list[float]] = {}
    for i, c in enumerate(cells):
        scheme, _, lane = c["lane"].rpartition(":")
        vals = levels.setdefault(scheme, _levels(client, scheme))
        k = int(lane) if lane.isdigit() else list(LANES.get(scheme, ())).index(lane)
        word = LABELS.get(c["input"], c["input"])
        held = Held(f"{who or 'tempo'}.{c['input']}", f"{who} {word}".strip(), COLOURS[c["input"]],
                    (("to", c["to"]),))
        if i:
            imgui.same_line(0.0, GAP)
        _cell(panel, held, vals[k] if k < len(vals) else 0.0,
              c["to"] in used or c["lane"] in used)


LANES = {"clock": ("beat", "bar")}      # the clock's lanes, in its feed's order


def controllers(panel, client) -> list[Held]:
    """The connected controllers, the players' in number order, then the rest."""
    from . import ui_players
    out: dict[str, Held] = {}
    view = client.players()
    for p in (view or {}).get("players") or []:
        for h in ui_players.learnable(panel, p["number"]):
            if h.state == "on" and h.kind in KINDS:
                out.setdefault(h.role, Held(f"controller.{h.role}", h.name, RED, role=h.role,
                                            kind=h.kind))
    return list(out.values())


ICONS = {"midi": "sliders_vertical", "gamepad": "gamepad_2", "hands": "hand"}


def _chip(panel, held: Held) -> None:
    from . import ui_kit
    lo, hi, lit = _press(panel, held, (CHIP_W, CELL_H))
    dl = imgui.get_window_draw_list()
    dl.add_rect_filled(lo, hi, _rgba((1.0, 1.0, 1.0), 0.07), ROUND)
    g = 16.0
    x, y = (lo.x + hi.x - g) / 2, (lo.y + hi.y - g) / 2
    if ui_kit.ready():
        ui_kit.mod("draw").icon(dl, ICONS[held.kind], x, y, g, (1.0, 1.0, 1.0, 0.9))
    else:
        word = held.words[:3]
        w = imgui.calc_text_size(word).x
        dl.add_text(imgui.ImVec2((lo.x + hi.x - w) / 2, y), _rgba((1.0, 1.0, 1.0), 0.9), word)
    _frame(dl, lo, hi, RED, lit, False)


def _group_w(label: str, cells: int, cell_w: float = CELL_W) -> float:
    return (min(imgui.calc_text_size(label).x, NAME_MAX) + 8.0 + cells * cell_w
            + max(cells - 1, 0) * GAP)


def shown(analyzers: list[dict], widths: list[float], room: float,
          first: str | None) -> tuple[list[dict], list[dict]]:
    """(the analyzers with room on the row, in listed order, those without):
    the one `first` names is kept before any other, then the listed order."""
    order = sorted(range(len(analyzers)), key=lambda i: (analyzers[i]["id"] != first, i))
    kept: set[int] = set()
    for i in order:
        if widths[i] + GROUP_GAP > room:
            break
        room -= widths[i] + GROUP_GAP
        kept.add(i)
    return ([a for i, a in enumerate(analyzers) if i in kept],
            [a for i, a in enumerate(analyzers) if i not in kept])


def draw(panel) -> None:
    """The row, `HEIGHT` tall, at the cursor, after the page it is dropped on."""
    st = _state(panel)
    client = ui_client.of(panel)
    got = client.automators() if client is not None else None
    on_ribbon = imgui.is_window_hovered(imgui.HoveredFlags_.allow_when_blocked_by_active_item)
    if client is None or got is None:
        let_go(panel)
        return
    lo, w = imgui.get_window_pos(), imgui.get_window_size()
    imgui.get_window_draw_list().add_line(lo, imgui.ImVec2(lo.x + w.x, lo.y), ui.u32(ui.LINE))
    used = set(got["used"])
    chips = controllers(panel, client)
    right = len(chips) * (CHIP_W + GAP) + PAD
    room = w.x - PAD - right - _group_w("Tempo", 2) - GROUP_GAP
    rows, waves = got["analyzers"], got["lfos"]
    widths = [_group_w(a["label"], len(a["cells"])) for a in rows]
    more_w = ui.chip_w(f"+{max(len(rows), len(waves))}") + GROUP_GAP
    if waves:       # as many as leave room for one analyzer and each group's "+n"
        first = max(widths, default=0.0) + GROUP_GAP + more_w if rows else 0.0
        count = min(len(waves), max(0, int((room - first - _group_w("LFO", 0) - GROUP_GAP - more_w)
                                           // (WAVE_W + GAP))))
        waves, hidden = waves[:count], waves[count:]
        room -= _group_w("LFO", count, WAVE_W) + GROUP_GAP + (more_w if hidden else 0.0)
    fits, rest = shown(rows, widths, room, st["first"])
    if rest:
        fits, rest = shown(rows, widths, room - more_w, st["first"])
    imgui.set_cursor_pos_x(PAD)
    for a in fits:
        _name(a["label"], NAME_MAX)
        _cells(panel, client, a["cells"], a["label"], used)
        imgui.same_line(0.0, GROUP_GAP)
    if rest:
        got_id = _more("analyzers", rest)
        st["first"] = got_id or st["first"]
        imgui.same_line(0.0, GROUP_GAP)
    _name("Tempo", NAME_MAX)
    _cells(panel, client, got["tempo"], "", used)
    if got["lfos"]:
        imgui.same_line(0.0, GROUP_GAP)
        _name("LFO", NAME_MAX)
        for v in waves:
            _wave(panel, _lfo(v), v, v["source"] in used)
            imgui.same_line(0.0, GAP)
        if hidden and (nid := _more("lfos", hidden)) is not None:     # picked up, as by a click
            at = imgui.get_item_rect_min()
            st["held"], st["from"] = _lfo(next(v for v in hidden if v["id"] == nid)), (at.x, at.y)
    for i, held in enumerate(chips):
        imgui.set_cursor_pos(imgui.ImVec2(w.x - right + i * (CHIP_W + GAP), (HEIGHT - CELL_H) / 2))
        _chip(panel, held)
    _settle(panel, on_ribbon)
    _carried(st)
    st["pid"] = st["node"] = None
    st["why"] = ""


def _more(key: str, rest: list[dict]) -> str | None:
    """Those of a group with no room, behind a chip; the id of the one picked."""
    popup, got = f"##ribbon.rest.{key}", None
    imgui.set_cursor_pos_y((HEIGHT - imgui.get_frame_height()) / 2)
    if ui.chip(f"+{len(rest)}##ribbon.more.{key}"):
        imgui.open_popup(popup)
    if imgui.begin_popup(popup):
        for a in rest:
            if imgui.selectable(f"{a['label']}##ribbon.rest.{a['id']}", False)[0]:
                got = a["id"]
        imgui.end_popup()
    return got


def _carried(st: dict) -> None:
    """What is held, beside the pointer, with a line back to its cell."""
    held = st["held"]
    if held is None:
        return
    dl, m = imgui.get_foreground_draw_list(), imgui.get_mouse_pos()
    a, col = st["from"] or (m.x, m.y), _rgba(held.colour)
    dl.add_bezier_quadratic(imgui.ImVec2(*a), imgui.ImVec2((a[0] + m.x) / 2, min(a[1], m.y) - 40.0),
                            m, col, 2.0)
    text = held.words
    if st["pid"] is not None:
        text = f"{text} → {st['label']}" + (", then move a control" if held.role else "")
    elif st["node"] is not None:
        text = st["why"] or f"{text} plays {st['label']}"
    size = imgui.calc_text_size(text)
    x = min(m.x + 14.0, imgui.get_io().display_size.x - size.x - 22.0)
    y = max(m.y - size.y - 24.0, 2.0)
    dl.add_rect_filled(imgui.ImVec2(x, y), imgui.ImVec2(x + size.x + 16.0, y + size.y + 10.0),
                       ui.u32(imgui.ImVec4(0.09, 0.09, 0.10, 0.97)), 6.0)
    dl.add_rect(imgui.ImVec2(x, y), imgui.ImVec2(x + size.x + 16.0, y + size.y + 10.0), col, 6.0, 1.5)
    dl.add_text(imgui.ImVec2(x + 8.0, y + 5.0), ui.u32(ui.TEXT), text)
