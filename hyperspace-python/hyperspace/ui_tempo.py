"""The clock's controls (tempo.py): the meta controller's, on GRAPH's head.

Tempo is one clock for both decks and every patch: a patch load, a deck
switch or a crossfade never moves it, and the LFOs and the sequencer only
read it. So its controls sit on the head's deck row (`ui_graph._deck_row`),
beside the decks and the crossfade, drawn whatever the side pane shows:

  ● ∘∘∘∘  [ 120.0 BPM ]  tap  −  +  trigger

- the **beat light** (red on the first `tempo.LIT` of every beat, the
  predicate the APC's METRONOME LED reads) and the bar's four beats, the
  current one lit (`beats`);
- **bpm**, the panel's compact slider on ``tempo.bpm``: drag or type a
  tempo;
- **tap** fires ``tempo.tap`` (B, the APC's TAP TEMPO);
- **−** / **+** step ``tempo.nudge`` a hundredth of a beat back or on
  (the APC's NUDGE);
- **trigger** fires ``lfo.trigger`` (⇧B, the APC's METRONOME): the
  downbeat is now, and every synced LFO and the sequencer's grid land on
  it.

The tempo node on the canvas (``group:tempo``, there while a desk row or a
route reaches the clock) shows the same controls as its selection view.

Every chip stands for its param: its hover is the param's, a right-click
opens the param's menu (Learn, Unbind) and a learn frames it. Nothing is
drawn without a clock (`Panel.clock`, a panel built without app.py).
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import ui
from .lfo import GROUP as LFO_GROUP
from .tempo import BEATS_PER_BAR
from .tempo import GROUP as TEMPO_GROUP

BEAT_R = 7.0          # the beat light's radius, px
BAR_PITCH = 12.0      # px between the bar's beat dots
BAR_R = 3.0           # a beat dot's radius
BEATS_GAP = 10.0      # px between the beat light and the first beat dot
BPM_W = 104.0         # the bpm slider, px
BPM = f"{TEMPO_GROUP}.bpm"
TAP = f"{TEMPO_GROUP}.tap"
NUDGE = f"{TEMPO_GROUP}.nudge"
TRIGGER = f"{LFO_GROUP}.trigger"
NUDGES = ((-1, "−", "back"), (1, "+", "on"))
CHIPS = ("tap", *(tag for _, tag, _ in NUDGES), "trigger")
NUDGE_TIP = "Nudge the downbeat {way} a hundredth of a beat (APC NUDGE {tag}): now {now}"
BEATS_TIP = ("beat {beat} of {of}. The light is the METRONOME LED; trigger puts beat 1 here. "
             "One clock for both decks: a patch load never moves it")


def beats_w() -> float:
    """The beat light and the bar's dots, side by side."""
    return 2 * BEAT_R + BEATS_GAP + BEATS_PER_BAR * BAR_PITCH


def beats(clock, h: float) -> None:
    """The beat light, then one dot per beat of the bar with the current one lit."""
    dl = imgui.get_window_draw_list()
    pos = imgui.get_cursor_screen_pos()
    cy = pos.y + h / 2
    on = clock.on_beat()
    dl.add_circle_filled(imgui.ImVec2(pos.x + BEAT_R, cy), BEAT_R,
                         ui.u32(ui.RED if on else ui.LINE))
    bar = int(clock.bar())
    x = pos.x + 2 * BEAT_R + BEATS_GAP
    for k in range(BEATS_PER_BAR):
        col = ui.TEXT if k == bar else ui.LINE
        dl.add_circle_filled(imgui.ImVec2(x + k * BAR_PITCH, cy), BAR_R, ui.u32(col))
    imgui.dummy(imgui.ImVec2(beats_w(), h))
    if imgui.is_item_hovered():
        ui.tooltip(BEATS_TIP.format(beat=bar + 1, of=BEATS_PER_BAR))


def shown(panel) -> bool:
    """Is there a clock to draw: the panel has one and its params are declared."""
    reg = getattr(panel, "reg", None)
    return (getattr(panel, "clock", None) is not None and reg is not None
            and all(pid in reg for pid in (BPM, TAP, NUDGE)))


def row_w() -> float:
    """What the controls take on one line."""
    sp = imgui.get_style().item_spacing.x
    return beats_w() + sp + BPM_W + sp + ui.chip_w(*CHIPS)


def row(panel) -> None:
    """The controls from the cursor: on one line where the room holds them
    (`row_w`), each going under the last where it does not (the side pane)."""
    clock = panel.clock
    beats(clock, imgui.get_frame_height())
    ui.beside(BPM_W)
    panel._slider(BPM, BPM_W)
    ui.beside(ui.chip_w("tap"))
    _chip(panel, TAP, "tap")
    nudge = panel.reg[NUDGE]
    for sign, tag, way in NUDGES:
        ui.beside(ui.chip_w(tag))
        # a step chip on the nudge param: the menu and the learn frame are
        # the param's, as on every control that stands for one
        if ui.chip(f"{tag}##{NUDGE}.{tag}"):
            nudge.step(sign)
        panel._tip(nudge, NUDGE_TIP.format(way=way, tag=tag, now=nudge.text()))
        panel._ctx(nudge, f".{tag}")    # (two chips, one param: each its own popup)
        panel._learn_frame(nudge)
    if TRIGGER in panel.reg:
        ui.beside(ui.chip_w("trigger"))
        _chip(panel, TRIGGER, "trigger")


def _chip(panel, pid: str, words: str) -> None:
    """A trigger param as a chip of the head's size: a click fires it."""
    p = panel.reg[pid]
    if ui.chip(f"{words}##{pid}"):
        p.toggle()
    panel._tip(p)
    panel._ctx(p)
    panel._learn_frame(p)
