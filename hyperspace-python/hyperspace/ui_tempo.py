"""The clock's controls (tempo.py): the meta controller's, on GRAPH's head.

Tempo is one clock for both decks and every patch: a patch load, a deck
switch or a crossfade never moves it, and the LFOs and the sequencer only
read it. So its controls sit at the head's right (`ui_graph._head`),
last of its cards, drawn whatever the side pane shows — one block,
`BLOCK_W` × `BLOCK_H`, or a bar that opens it where the head is too
narrow for every card (`ui_graph.head_bars`):

  ┌──────────────────────┐ ┌───┐
  │ TAP           3 taps │ │ + │
  │       120.0          │ │4/4│
  │                      │ │ − │
  │ ▬▬▬ ▬▬▬ ▬▬▬ ▬▬▬      │ │one│
  └──────────────────────┘ └───┘
  (    Link to Rekordbox        )

- the **pad** (`pad`) is ``tempo.tap`` (B, the APC's TAP TEMPO), the
  tempo printed on it. It taps on the press, not the release: a tap is
  when the finger lands. ⌘-click makes it a field to type a tempo into
  (`_typed`), as ⌘-click does on every slider: Enter or a click away sets
  ``tempo.bpm``, Esc leaves it. It goes red for `PRESS_S` after any tap, the key's
  and the APC's too, counts the burst in its corner, and its border is the
  beat light (red on the one). Along its foot, one segment per beat of
  the bar, the current one lit, a wider gap where a group starts (6/8 is
  3+3: `tempo.Clock.accents`);
- the **rail** (`rail`): **+** / **−** step ``tempo.bpm`` a whole BPM,
  a tenth with ⇧; the **meter** (``tempo.meter``) opens the meters to
  pick from; **one** fires ``lfo.trigger`` (⇧B, the APC's METRONOME): the
  downbeat is now, and every synced LFO and the sequencer's grid land on
  it;
- the **link** (`link_row`), under both: "Link to Rekordbox" until it is
  pressed (``link``), then what the link hears (`linkfollow.Follower.words`): whether
  Rekordbox runs, whether its LINK is on, and linked, how many Link peers.
  Pressed again it lets go and the clock runs free from where it was.
  Linked, the pad says LINK where it said TAP: the tempo and the beat are
  the DJ's, and a tap, a step or a typed tempo holds for a frame; **one**
  still puts beat 1 on the nearest beat, and nudge still shifts the grid.

The tempo node on the canvas (``group:tempo``, there while a desk row or a
route reaches the clock) shows the block as its selection view, and under
it what the head leaves out (`view`): the bpm as a slider to drag or type,
and nudge − / +, which step ``tempo.nudge`` a hundredth of a beat (the
APC's NUDGE).

Every control stands for its param: its hover is the param's, a right-click
opens the param's menu (Learn, Unbind) and a learn frames it. Nothing is
drawn without a clock (`Panel.clock`, a panel built without app.py).

The block reads and writes through the panel's client (`ui_client`): the
clock as it stands is `PanelClient.tempo` (a reading, `surface.tempo`), the
params are `ParamView`s, a tap and **one** are a ``press``, a step, a typed
tempo, a meter and a nudge a ``set``, each a click and one undo step, and the
link the ``link`` verb.
"""

from __future__ import annotations

from typing import Any

from imgui_bundle import imgui

from . import ui, ui_block, ui_client
from .modspec import LFO_GROUP, METERS, TEMPO_GROUP
from .surface import Command

PAD_W = 176.0         # the pad, px
BLOCK_H = ui_block.BLOCK_H
RAIL_W = ui_block.RAIL_W
RAIL_GAP = ui_block.RAIL_GAP
RAIL_STEP_GAP = ui_block.RAIL_STEP_GAP
BLOCK_W = PAD_W + RAIL_GAP + RAIL_W
LINK_H = ui_block.FOOT_H          # the link's row under the pad and the rail
LINK_GAP = ui_block.FOOT_GAP
PAD_ROUND = ui_block.PAD_ROUND
PAD_INSET = ui_block.PAD_INSET
READ_PX = 38.0        # the tempo's whole beats on the pad
FRAC_PX = 18.0        # …and its tenth
SEG_H = ui_block.SEG_H          # a beat's segment along the pad's foot
SEG_GAP = 2.0
GROUP_GAP = 5.0       # where a group starts, the gap is this wide instead
PRESS_S = 0.11        # s the pad stays red after a tap
TYPED_PX = 30.0       # the typed tempo's face
SURFACE = ui_block.SURFACE
ACCENT = ui_block.ACCENT         # a group's first beat, idle
BEAT_EDGE = ui_block.HOT_EDGE    # the border on a beat that is not the one
PRESSED_SEG = ui_block.PRESSED_SEG

BEAT_R = 7.0          # the sequencer's beat light (`beats`): its radius, px
BAR_PITCH = 12.0      # px between the bar's beat dots
BAR_R = 3.0           # a beat dot's radius
BEATS_GAP = 10.0      # px between the beat light and the first beat dot
BPM_W = 104.0         # the bpm slider in `view`, px

BPM = f"{TEMPO_GROUP}.bpm"
TAP = f"{TEMPO_GROUP}.tap"
NUDGE = f"{TEMPO_GROUP}.nudge"
METER = f"{TEMPO_GROUP}.meter"
TRIGGER = f"{LFO_GROUP}.trigger"
METER_POPUP = "##tempo.meters"
STEPS = ((1, "+", "on"), (-1, "−", "back"))
NUDGE_TIP = "Nudge the downbeat {way} a hundredth of a beat (APC NUDGE {tag}): now {now}"
STEP_TIP = "{dir} BPM {way}; with ⇧ a tenth. Now {now}"
PAD_TIP = ("Tap on the beat (B, the APC's TAP TEMPO): two or more taps within 2 s set the "
           "BPM. ⌘-click to type a tempo. Tapping never moves the downbeat; one does. The "
           "border is the beat light, red on the one; the foot is the bar")
ONE_TIP = ("The downbeat is now (⇧B, the APC's METRONOME): every synced LFO and the "
           "sequencer land on it. Press it on the one after tapping")
BEATS_TIP = ("beat {beat} of {of}. The light is the METRONOME LED; one puts beat 1 here. "
             "One clock for both decks: a patch load never moves it")


def now(panel) -> dict[str, Any] | None:
    """The clock as the panel's client reads it this frame (`PanelClient.tempo`);
    None: no client, or no clock."""
    c = ui_client.of(panel)
    return None if c is None else c.tempo()


def _client(panel) -> ui_client.PanelClient:
    got = ui_client.of(panel)
    if got is None:
        raise RuntimeError("the tempo block reads and writes through the panel's client")
    return got


def shown(panel) -> bool:
    """Is there a clock to draw: the panel has one and its params are declared."""
    c = ui_client.of(panel)
    return (c is not None and c.tempo() is not None
            and all(c.describe(pid) is not None for pid in (BPM, TAP, NUDGE, METER)))


def block(panel) -> None:
    """The pad and its rail from the cursor, `BLOCK_W` × `BLOCK_H`; in a room
    narrower than that (the side pane at its narrowest) the rail is a row
    under the pad, as wide as it."""
    across = imgui.get_content_region_avail().x < BLOCK_W - 0.5
    imgui.begin_group()
    pad(panel)
    if not across:
        imgui.same_line(0.0, RAIL_GAP)
    rail(panel, across)
    imgui.dummy(imgui.ImVec2(0.0, LINK_GAP - imgui.get_style().item_spacing.y))
    link_row(panel, PAD_W if across else BLOCK_W)
    imgui.end_group()


# ---------------------------------------------------------------- the link

LINK = "tempo.link"   # the row's imgui id: the link is no param
LINK_WORDS = "Link to Rekordbox"
DAW_WORDS = "Following the DAW"
DAW_TIP = ("The DAW's plugin drives the tempo, and the bar while it plays; its Send tempo "
           "switch stops it. Click to follow Rekordbox instead.")
LINK_TIP = ("Follow Rekordbox's tempo and beat, read off its window: allow Accessibility "
            "access in System Settings. Away from macOS it follows Rekordbox over Link "
            "instead (LINK on, globally and on the deck). Nothing here changes Rekordbox. "
            "Linked, one still says which beat is bar 1.")
LINKED_TIP = ("{words}. Rekordbox drives the clock; one puts bar 1 on the nearest beat, "
              "nudge shifts the grid against it. Click to unlink: the clock runs free "
              "from where it is.")


def link_words(t: dict[str, Any]) -> str:
    """The link row's words, from a clock's reading `t`: the offer, or what the link hears."""
    link = t["link"]
    if link is None:
        return DAW_WORDS if t.get("daw") else LINK_WORDS
    return link["words"]


def linked(t: dict[str, Any]) -> bool:
    """Does the clock read as `t` follow a Link session that is linked?"""
    link = t["link"]
    return link is not None and bool(link["linked"])


def link_row(panel, width: float) -> None:
    """The link: a click links the clock to Rekordbox, another lets it go."""
    client = _client(panel)
    t = client.tempo()
    if t is None:
        return
    free = t["link"] is None
    words = link_words(t)
    imgui.push_font(_face("micro"), ui.FONT_MICRO)
    hit = ui.chip(f"{words}##{LINK}", imgui.ImVec2(width, LINK_H))
    imgui.pop_font()
    if hit:
        client.send(Command("link", args={"on": free}),
                    label=LINK_WORDS if free else "Unlink from Rekordbox")
    if imgui.is_item_hovered():
        ui.tooltip((DAW_TIP if t.get("daw") else LINK_TIP) if free
                   else LINKED_TIP.format(words=words))


# ---------------------------------------------------------------- the pad

def _face(role: str):
    """The panel's face for `role`, or imgui's own where none was loaded."""
    return ui._FONTS.get(role) or imgui.get_font()


def pressed(t: dict[str, Any], held: bool = False) -> bool:
    """Lit as pressed: held down, or a tap from anywhere under `PRESS_S` ago
    (`t` a clock's reading)."""
    since = t["since_tap"]
    return held or since is not None and since < PRESS_S


def burst_words(t: dict[str, Any]) -> str:
    """The pad's corner: how many taps the running burst has, else what it reads."""
    n = t["taps"]
    if not n:
        return "BPM"
    return f"{n} tap" + ("s" if n > 1 else "")


def bpm_parts(bpm: float) -> tuple[str, str]:
    """``120.0`` as ("120", ".0"): the pad draws the tenth smaller."""
    whole, _, frac = f"{bpm:.1f}".partition(".")
    return whole, "." + frac


def segments(width: float, n: int, accents) -> list[tuple[float, float]]:
    """The bar's segments across `width`: (x, w) per beat from 0, a group's
    first beat after a `GROUP_GAP` (beat 0 after none)."""
    starts = set(accents) - {0}
    gaps = (n - 1 - len(starts)) * SEG_GAP + len(starts) * GROUP_GAP
    w = max(1.0, (width - gaps) / n)
    out, x = [], 0.0
    for k in range(n):
        if k:
            x += GROUP_GAP if k in starts else SEG_GAP
        out.append((x, w))
        x += w
    return out


def pad(panel) -> None:
    """``tempo.tap`` as the pad, the tempo on it (see the module docstring)."""
    client = _client(panel)
    t, p = client.tempo(), client.view(TAP)
    if t is None or p is None:
        return
    pos = imgui.get_cursor_screen_pos()
    if typing(panel):
        _typed(panel, pos)
        return
    imgui.invisible_button(f"tap##{TAP}", imgui.ImVec2(PAD_W, BLOCK_H))
    if imgui.is_item_activated():           # on the press: the tap is when it lands
        if imgui.get_io().key_ctrl:         # ⌘ on the Mac, where imgui reads it as Ctrl
            panel._tempo_typed = {"text": f"{t['bpm']:.1f}", "focus": True}
        else:
            panel._press(p)
    lit = pressed(t, imgui.is_item_active())
    beat = int(t["bar"])
    on = t["on_beat"]
    dl = imgui.get_window_draw_list()
    lo, hi = pos, imgui.ImVec2(pos.x + PAD_W, pos.y + BLOCK_H)
    dl.add_rect_filled(lo, hi, ui.u32(ui.RED if lit else SURFACE), PAD_ROUND)
    edge = ui.RED if lit or (on and beat == 0) else (BEAT_EDGE if on else ui.LINE)
    dl.add_rect(lo, hi, ui.u32(edge), PAD_ROUND, 1.5)
    ink = ui.TEXT
    sub = ui.TEXT if lit else ui.DIM
    x0, y0 = pos.x + PAD_INSET.x, pos.y + PAD_INSET.y
    inner = PAD_W - 2 * PAD_INSET.x
    micro = _face("micro")
    dl.add_text(micro, ui.FONT_MICRO, imgui.ImVec2(x0, y0), ui.u32(sub),
                "LINK" if linked(t) else "TAP")
    words = burst_words(t)
    imgui.push_font(micro, ui.FONT_MICRO)
    ww = imgui.calc_text_size(words).x
    imgui.pop_font()
    dl.add_text(micro, ui.FONT_MICRO, imgui.ImVec2(x0 + inner - ww, y0), ui.u32(sub), words)
    whole, frac = bpm_parts(t["bpm"])
    num = _face("num")
    imgui.push_font(num, READ_PX)
    w_whole = imgui.calc_text_size(whole).x
    imgui.pop_font()
    imgui.push_font(num, FRAC_PX)
    w_frac = imgui.calc_text_size(frac).x
    imgui.pop_font()
    tx = pos.x + (PAD_W - w_whole - w_frac) / 2
    ty = pos.y + (BLOCK_H - READ_PX) / 2 + 1
    dl.add_text(num, READ_PX, imgui.ImVec2(tx, ty), ui.u32(ink), whole)
    # the tenth on the whole's baseline: both faces' baselines sit at ~0.8 of a size
    dl.add_text(num, FRAC_PX, imgui.ImVec2(tx + w_whole, ty + 0.8 * (READ_PX - FRAC_PX)),
                ui.u32(sub), frac)
    n = t["beats_per_bar"]
    accents = t["accents"]
    sy = pos.y + BLOCK_H - PAD_INSET.y - SEG_H
    for k, (sx, sw) in enumerate(segments(inner, n, accents)):
        if k == beat:
            col = ui.TEXT if lit or k else ui.RED
        elif lit:
            col = PRESSED_SEG
        else:
            col = ACCENT if k in accents else ui.LINE
        dl.add_rect_filled(imgui.ImVec2(x0 + sx, sy), imgui.ImVec2(x0 + sx + sw, sy + SEG_H),
                           ui.u32(col), SEG_H / 2)
    if words == "BPM" and not lit:          # no hover over the bar while tapping
        panel._tip(p, PAD_TIP)
    panel._ctx(p)
    panel._learn_frame(p)


# ---------------------------------------------------------------- a typed tempo

def typing(panel) -> bool:
    """Is a tempo being typed on the pad (`panel._tempo_typed`, the field's
    text and whether it still wants the keyboard; the meta controller's, never
    saved)?"""
    return getattr(panel, "_tempo_typed", None) is not None


def typed_bpm(text: str) -> float | None:
    """The tempo the field says, or None where it says none."""
    try:
        v = float(text.strip().replace(",", "."))
    except ValueError:
        return None
    return v if v > 0 else None


def _typed(panel, pos) -> None:
    """The pad as a field: Enter or a click away sets ``tempo.bpm`` (clamped
    as the clock clamps), Esc or nothing typed leaves it."""
    st, bpm = panel._tempo_typed, _client(panel).view(BPM)
    dl = imgui.get_window_draw_list()
    lo, hi = pos, imgui.ImVec2(pos.x + PAD_W, pos.y + BLOCK_H)
    dl.add_rect_filled(lo, hi, ui.u32(SURFACE), PAD_ROUND)
    dl.add_rect(lo, hi, ui.u32(ui.RED), PAD_ROUND, 1.5)
    micro = _face("micro")
    x0, y0 = pos.x + PAD_INSET.x, pos.y + PAD_INSET.y
    dl.add_text(micro, ui.FONT_MICRO, imgui.ImVec2(x0, y0), ui.u32(ui.DIM), "TYPE A TEMPO")
    imgui.push_font(_face("num"), TYPED_PX)
    h = imgui.get_frame_height()
    imgui.set_cursor_screen_pos(imgui.ImVec2(x0, pos.y + (BLOCK_H - h) / 2 + 4))
    if st["focus"]:
        imgui.set_keyboard_focus_here()
        st["focus"] = False
    imgui.set_next_item_width(PAD_W - 2 * PAD_INSET.x)
    flags = (imgui.InputTextFlags_.chars_decimal | imgui.InputTextFlags_.enter_returns_true
             | imgui.InputTextFlags_.auto_select_all)
    entered, st["text"] = imgui.input_text(f"##{BPM}.typed", st["text"], flags)
    imgui.pop_font()
    if entered or imgui.is_item_deactivated():
        v = typed_bpm(st["text"])
        if v is not None and bpm is not None and not imgui.is_key_pressed(imgui.Key.escape):
            panel._set(bpm, {"value": v})
        panel._tempo_typed = None
    imgui.set_cursor_screen_pos(pos)
    imgui.dummy(imgui.ImVec2(PAD_W, BLOCK_H))


# ---------------------------------------------------------------- the rail

def rail_chip_h() -> float:
    return (BLOCK_H - 3 * RAIL_STEP_GAP) / 4


def rail(panel, across: bool = False) -> None:
    """+, the meter, −, one: stacked down the pad's right, each the pad's
    quarter; `across`, side by side in a row the pad's width."""
    client = _client(panel)
    pos = imgui.get_cursor_screen_pos()
    h = rail_chip_h()
    w = (PAD_W - 3 * RAIL_STEP_GAP) / 4 if across else RAIL_W
    size = imgui.ImVec2(w, h)
    imgui.begin_group()
    for row, what in enumerate(("+", "meter", "−", "one")):
        imgui.set_cursor_screen_pos(
            imgui.ImVec2(pos.x + row * (w + RAIL_STEP_GAP), pos.y) if across
            else imgui.ImVec2(pos.x, pos.y + row * (h + RAIL_STEP_GAP)))
        if what == "meter":
            _meter_chip(panel, client.view(METER), size)
        elif what == "one":
            p = client.view(TRIGGER)
            if p is not None:
                if ui.chip(f"one##{TRIGGER}", size):
                    panel._press(p)
                panel._tip(p, ONE_TIP)
                panel._ctx(p)
                panel._learn_frame(p)
        else:
            sign = 1 if what == "+" else -1
            _step_chip(panel, client.view(BPM), sign, what, size)
    imgui.end_group()


def step_bpm(bpm: float, sign: int, fine: bool) -> float:
    """The tempo a + / − press asks for from `bpm`: a whole BPM, a tenth when `fine`."""
    return round(bpm + sign * (0.1 if fine else 1.0), 1)


def _step_chip(panel, bpm: ui_client.ParamView | None, sign: int, tag: str, size) -> None:
    """A + / − chip on ``tempo.bpm`` (`bpm`, its view)."""
    if bpm is None:
        return
    if ui.chip(f"{tag}##{BPM}.{tag}", size) and bpm.base is not None:
        panel._set(bpm, {"value": step_bpm(float(bpm.base), sign, imgui.get_io().key_shift)})
    panel._tip(bpm, lambda: STEP_TIP.format(dir="+1" if sign > 0 else "−1",
                                            way="faster" if sign > 0 else "slower",
                                            now=bpm.text()))
    panel._ctx(bpm, f".{tag}")    # (two chips, one param: each its own popup)
    panel._learn_frame(bpm)


def _meter_chip(panel, meter: ui_client.ParamView | None, size) -> None:
    """The meter (`meter`, ``tempo.meter``'s view) in words; a click opens
    every meter to pick from."""
    if meter is None:
        return
    imgui.push_font(_face("micro"), ui.FONT_MICRO)
    if ui.chip(f"{meter.text()}##{METER}", size):
        imgui.open_popup(METER_POPUP)
    imgui.pop_font()
    panel._tip(meter)
    panel._ctx(meter)
    panel._learn_frame(meter)
    if imgui.begin_popup(METER_POPUP):
        ui._micro("meter")
        for i, words in enumerate(METERS):
            if imgui.selectable(f"{words}##{METER}.{i}", i == meter.base)[0]:
                panel._choose(meter, i)
        imgui.end_popup()


# ---------------------------------------------------------------- the node's view

def view(panel) -> None:
    """The tempo node's selection view: the block, then the bpm to drag or
    type and nudge − / +."""
    block(panel)
    panel._slider(BPM, BPM_W)
    _nudge_chips(panel, _client(panel).view(NUDGE))


def _nudge_chips(panel, nudge: ui_client.ParamView | None) -> None:
    """Nudge − / + on ``tempo.nudge`` (`nudge`, its view), beside the bpm."""
    if nudge is None:
        return
    for sign, tag, way in STEPS:
        ui.beside(ui.chip_w(tag))
        # a step chip on the nudge param: the menu and the learn frame are
        # the param's, as on every control that stands for one
        if ui.chip(f"{tag}##{NUDGE}.{tag}") and nudge.steps:
            panel._set(nudge, {"norm": nudge_norm(nudge.position(), nudge.steps, sign)})
        panel._tip(nudge, NUDGE_TIP.format(way=way, tag=tag, now=nudge.text()))
        panel._ctx(nudge, f".{tag}")    # (two chips, one param: each its own popup)
        panel._learn_frame(nudge)


def nudge_norm(position: int, steps: int, sign: int) -> float:
    """The norm a nudge − / + asks for: one detent from `position` of
    `steps` (above 0), held to the ends."""
    return min(max((position + sign) / steps, 0.0), 1.0)


# ---------------------------------------------------------------- the sequencer's light

def beats_w(t: dict[str, Any]) -> float:
    """The beat light and the bar's dots, side by side (`t` a clock's reading)."""
    return 2 * BEAT_R + BEATS_GAP + t["beats_per_bar"] * BAR_PITCH


def beats(t: dict[str, Any], h: float) -> None:
    """The beat light, then one dot per beat of the bar with the current one
    lit (`t` a clock's reading, `now`)."""
    dl = imgui.get_window_draw_list()
    pos = imgui.get_cursor_screen_pos()
    cy = pos.y + h / 2
    dl.add_circle_filled(imgui.ImVec2(pos.x + BEAT_R, cy), BEAT_R,
                         ui.u32(ui.RED if t["on_beat"] else ui.LINE))
    bar, n = int(t["bar"]), t["beats_per_bar"]
    x = pos.x + 2 * BEAT_R + BEATS_GAP
    for k in range(n):
        col = ui.TEXT if k == bar else ui.LINE
        dl.add_circle_filled(imgui.ImVec2(x + k * BAR_PITCH, cy), BAR_R, ui.u32(col))
    imgui.dummy(imgui.ImVec2(beats_w(t), h))
    if imgui.is_item_hovered():
        ui.tooltip(BEATS_TIP.format(beat=bar + 1, of=n))
