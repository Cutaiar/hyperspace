"""The clock's controls (tempo.py): the meta controller's, on GRAPH's head.

Tempo is one clock for both decks and every patch: a patch load, a deck
switch or a crossfade never moves it, and the LFOs and the sequencer only
read it. So its controls sit at the head's right (`ui_graph._head`),
beside the decks and the canvas's chips, drawn whatever the side pane
shows — one block, `BLOCK_W` × `BLOCK_H`:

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
- the **link** (`link_row`), under both: "Link to Rekordbox or CDJs" until
  it is pressed (`link_up`), then what it hears (`link_words`): a CDJ
  followed (`prolink.Listener`), else whether Rekordbox runs, whether its
  LINK is on, and linked, how many Link peers (`linkfollow.Follower`).
  Pressed again it lets go and the clock runs free from where it was.
  Linked, the pad says LINK where it said TAP: the tempo and the beat are
  the DJ's — from a CDJ in 4/4 the bar too — and a tap, a step or a typed
  tempo holds for a frame; by Link **one** still puts beat 1 on the
  nearest beat, and nudge still shifts the grid.

The tempo node on the canvas (``group:tempo``, there while a desk row or a
route reaches the clock) shows the block as its selection view, and under
it what the head leaves out (`view`): the bpm as a slider to drag or type,
and nudge − / +, which step ``tempo.nudge`` a hundredth of a beat (the
APC's NUDGE).

Every control stands for its param: its hover is the param's, a right-click
opens the param's menu (Learn, Unbind) and a learn frames it. Nothing is
drawn without a clock (`Panel.clock`, a panel built without app.py).
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import idle_lights, linkfollow, prolink, tempo, ui
from .lfo import GROUP as LFO_GROUP
from .tempo import GAP, METERS
from .tempo import GROUP as TEMPO_GROUP

PAD_W = 176.0         # the pad, px
BLOCK_H = 88.0        # the pad's height, and the rail's
RAIL_W = 36.0
RAIL_GAP = 6.0        # px between the pad and the rail
RAIL_STEP_GAP = 4.0   # px between the rail's chips
BLOCK_W = PAD_W + RAIL_GAP + RAIL_W
LINK_H = 20.0         # the link's row under the pad and the rail
LINK_GAP = 6.0        # px between the pad and the link's row
PAD_ROUND = 14.0
PAD_INSET = imgui.ImVec2(10, 8)
READ_PX = 38.0        # the tempo's whole beats on the pad
FRAC_PX = 18.0        # …and its tenth
SEG_H = 4.0           # a beat's segment along the pad's foot
SEG_GAP = 2.0
GROUP_GAP = 5.0       # where a group starts, the gap is this wide instead
PRESS_S = 0.11        # s the pad stays red after a tap
TYPED_PX = 30.0       # the typed tempo's face
SURFACE = imgui.ImVec4(0.086, 0.086, 0.094, 1.0)
ACCENT = imgui.ImVec4(0.36, 0.36, 0.39, 1.0)       # a group's first beat, idle
BEAT_EDGE = imgui.ImVec4(0.42, 0.42, 0.45, 1.0)    # the border on a beat that is not the one
PRESSED_SEG = imgui.ImVec4(1, 1, 1, 0.4)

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


def shown(panel) -> bool:
    """Is there a clock to draw: the panel has one and its params are declared."""
    reg = getattr(panel, "reg", None)
    return (getattr(panel, "clock", None) is not None and reg is not None
            and all(pid in reg for pid in (BPM, TAP, NUDGE, METER)))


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
LINK_WORDS = "Link to Rekordbox or CDJs"
REKORDBOX = "rekordbox"   # its process: while it runs here, the CDJs' port is its own
LINK_TIP = ("Follow the DJ's tempo and beat. CDJs on this Mac's network are followed first: "
            "the playing deck that is on air, and its bar. Else Rekordbox on this Mac: in "
            "Performance mode turn on the global LINK button and LINK on the deck that sets "
            "the tempo; one still says which beat is bar 1. Nothing here changes the DJ's tempo.")
LINKED_TIP = ("{words}. The DJ's tempo and beat drive the clock (from CDJs, the bar too, in "
              "4/4); nudge shifts the grid against it. Click to unlink: the clock runs free "
              "from where it is.")


def link_up(clock) -> None:
    """Link the clock to the CDJs on the network, else to Rekordbox by Link.
    The CDJs' port is not touched while Rekordbox runs on this computer: its
    own link to CDJs needs it. The first look at the process list is the
    listener's, off the frame, before it opens the port."""
    watch = idle_lights.AppWatch([REKORDBOX])
    looked = []

    def allowed() -> bool:
        if not looked:
            watch.check()
            looked.append(True)
        return not watch.running

    linkfollow.connect(clock, tempo.Either(prolink.Listener(allowed=allowed),
                                           linkfollow.Follower(watch=watch)))


def link_words(clock) -> str:
    """The link row's words: the offer, or what the link hears — the CDJs'
    when one is followed or any was heard and Link has nobody, else Link's."""
    link = clock.link
    if link is None:
        return LINK_WORDS
    sources = getattr(link, "sources", None)
    if not sources:
        return link.words()
    cdjs, session = sources
    if cdjs.linked:
        return cdjs.words()
    if session.linked:
        return session.words()
    return cdjs.words() or session.words()


def linked(clock) -> bool:
    return clock.link is not None and bool(getattr(clock.link, "linked", False))


def link_row(panel, width: float) -> None:
    """The link: a click links the clock to Rekordbox, another lets it go."""
    clock = panel.clock
    words = link_words(clock)
    imgui.push_font(_face("micro"), ui.FONT_MICRO)
    hit = ui.chip(f"{words}##{LINK}", imgui.ImVec2(width, LINK_H))
    imgui.pop_font()
    if hit:
        if clock.link is None:
            link_up(clock)
        else:
            linkfollow.disconnect(clock)
    if imgui.is_item_hovered():
        ui.tooltip(LINK_TIP if clock.link is None else LINKED_TIP.format(words=words))


# ---------------------------------------------------------------- the pad

def _face(role: str):
    """The panel's face for `role`, or imgui's own where none was loaded."""
    return ui._FONTS.get(role) or imgui.get_font()


def pressed(clock, held: bool = False) -> bool:
    """Lit as pressed: held down, or a tap from anywhere under `PRESS_S` ago."""
    return held or bool(clock.taps) and clock.t - clock.taps[-1] < PRESS_S


def burst_words(clock) -> str:
    """The pad's corner: how many taps the running burst has, else what it reads."""
    taps = clock.taps
    if not taps or clock.t - taps[-1] > GAP:
        return "BPM"
    return f"{len(taps)} tap" + ("s" if len(taps) > 1 else "")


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
    clock, p = panel.clock, panel.reg[TAP]
    pos = imgui.get_cursor_screen_pos()
    if typing(panel):
        _typed(panel, pos)
        return
    imgui.invisible_button(f"tap##{TAP}", imgui.ImVec2(PAD_W, BLOCK_H))
    if imgui.is_item_activated():           # on the press: the tap is when it lands
        if imgui.get_io().key_ctrl:         # ⌘ on the Mac, where imgui reads it as Ctrl
            panel._tempo_typed = {"text": f"{clock.bpm:.1f}", "focus": True}
        else:
            p.toggle()
    lit = pressed(clock, imgui.is_item_active())
    beat = int(clock.bar())
    on = clock.on_beat()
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
                "LINK" if linked(clock) else "TAP")
    words = burst_words(clock)
    imgui.push_font(micro, ui.FONT_MICRO)
    ww = imgui.calc_text_size(words).x
    imgui.pop_font()
    dl.add_text(micro, ui.FONT_MICRO, imgui.ImVec2(x0 + inner - ww, y0), ui.u32(sub), words)
    whole, frac = bpm_parts(clock.bpm)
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
    n = clock.beats_per_bar
    accents = clock.accents()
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
    if burst_words(clock) == "BPM":         # no hover over the bar while tapping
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
    st, bpm = panel._tempo_typed, panel.reg[BPM]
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
        if v is not None and not imgui.is_key_pressed(imgui.Key.escape):
            bpm.set(v)
        panel._tempo_typed = None
    imgui.set_cursor_screen_pos(pos)
    imgui.dummy(imgui.ImVec2(PAD_W, BLOCK_H))


# ---------------------------------------------------------------- the rail

def rail_chip_h() -> float:
    return (BLOCK_H - 3 * RAIL_STEP_GAP) / 4


def rail(panel, across: bool = False) -> None:
    """+, the meter, −, one: stacked down the pad's right, each the pad's
    quarter; `across`, side by side in a row the pad's width."""
    clock, reg = panel.clock, panel.reg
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
            _meter_chip(panel, size)
        elif what == "one":
            if TRIGGER in reg:
                p = reg[TRIGGER]
                if ui.chip(f"one##{TRIGGER}", size):
                    p.toggle()
                panel._tip(p, ONE_TIP)
                panel._ctx(p)
                panel._learn_frame(p)
        else:
            sign = 1 if what == "+" else -1
            _step_chip(panel, clock, sign, what, size)
    imgui.end_group()


def step_bpm(clock, sign: int, fine: bool) -> float:
    """The tempo a + / − press asks for: a whole BPM, a tenth when `fine`."""
    return round(clock.bpm + sign * (0.1 if fine else 1.0), 1)


def _step_chip(panel, clock, sign: int, tag: str, size) -> None:
    bpm = panel.reg[BPM]
    if ui.chip(f"{tag}##{BPM}.{tag}", size):
        bpm.set(step_bpm(clock, sign, imgui.get_io().key_shift))
    panel._tip(bpm, lambda: STEP_TIP.format(dir="+1" if sign > 0 else "−1",
                                            way="faster" if sign > 0 else "slower",
                                            now=bpm.text()))
    panel._ctx(bpm, f".{tag}")    # (two chips, one param: each its own popup)
    panel._learn_frame(bpm)


def _meter_chip(panel, size) -> None:
    """The meter in words; a click opens every meter to pick from."""
    meter = panel.reg[METER]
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
                meter.set(i)
        imgui.end_popup()


# ---------------------------------------------------------------- the node's view

def view(panel) -> None:
    """The tempo node's selection view: the block, then the bpm to drag or
    type and nudge − / +."""
    block(panel)
    panel._slider(BPM, BPM_W)
    nudge = panel.reg[NUDGE]
    for sign, tag, way in STEPS:
        ui.beside(ui.chip_w(tag))
        # a step chip on the nudge param: the menu and the learn frame are
        # the param's, as on every control that stands for one
        if ui.chip(f"{tag}##{NUDGE}.{tag}"):
            nudge.step(sign)
        panel._tip(nudge, NUDGE_TIP.format(way=way, tag=tag, now=nudge.text()))
        panel._ctx(nudge, f".{tag}")    # (two chips, one param: each its own popup)
        panel._learn_frame(nudge)


# ---------------------------------------------------------------- the sequencer's light

def beats_w(clock) -> float:
    """The beat light and the bar's dots, side by side."""
    return 2 * BEAT_R + BEATS_GAP + clock.beats_per_bar * BAR_PITCH


def beats(clock, h: float) -> None:
    """The beat light, then one dot per beat of the bar with the current one lit."""
    dl = imgui.get_window_draw_list()
    pos = imgui.get_cursor_screen_pos()
    cy = pos.y + h / 2
    on = clock.on_beat()
    dl.add_circle_filled(imgui.ImVec2(pos.x + BEAT_R, cy), BEAT_R,
                         ui.u32(ui.RED if on else ui.LINE))
    bar, n = int(clock.bar()), clock.beats_per_bar
    x = pos.x + 2 * BEAT_R + BEATS_GAP
    for k in range(n):
        col = ui.TEXT if k == bar else ui.LINE
        dl.add_circle_filled(imgui.ImVec2(x + k * BAR_PITCH, cy), BAR_R, ui.u32(col))
    imgui.dummy(imgui.ImVec2(beats_w(clock), h))
    if imgui.is_item_hovered():
        ui.tooltip(BEATS_TIP.format(beat=bar + 1, of=n))
