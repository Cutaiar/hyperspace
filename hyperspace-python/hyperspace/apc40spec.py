"""The APC40 mk1's protocol numbers and its face: every note, CC and LED
velocity Akai's "APC40 Communications Protocol" (rev 1) names, the
velocities a row's light takes (`blink_of`, `filled_of`, `shade_of`),
Akai's name for each control (`control_name`), and the layout the panel
draws the desk by (`LAYOUT`, `controls`, `glyph`, `named`).

Pure numbers, words and value types, so the panel may import it as well as
the MIDI adapter (`apc40` re-exports every name). Channels are 0-based; the
eight track strips are channels 0–7."""

from __future__ import annotations

from dataclasses import dataclass

IDLE_SET = "apc40"        # the light set an idle animation plays with none named (`idle_lights`)
PORT_MATCH = "APC40"      # what its MIDI port's name holds
DEVICE_KNOBS = range(0x10, 0x18)
TRACK_KNOBS = range(0x30, 0x38)
CC_FADER, CC_MASTER, CC_XFADE, CC_CUE = 0x07, 0x0E, 0x0F, 0x2F

# The protocol table: every note, ring mode and LED velocity the APC40 mk1
# speaks, whether or not DEFAULT_MAP below uses it (N_DEV_L/R, N_SEND_B/C,
# RING_SINGLE / RING_PAN and the red and yellow blinks by name are unused
# and kept as the reference for a hand-edited meta.desk; a blink is
# sent through `blink_of`).
N_ARM, N_SOLO, N_ACTIVATOR, N_SELECT, N_CLIPSTOP = 0x30, 0x31, 0x32, 0x33, 0x34
N_CLIP = [0x35, 0x36, 0x37, 0x38, 0x39]          # rows 1–5
N_CLIPTRACK, N_DEVICE_ON, N_DEV_L, N_DEV_R = 0x3A, 0x3B, 0x3C, 0x3D
N_DETAIL, N_QUANT, N_OVERDUB, N_METRO = 0x3E, 0x3F, 0x40, 0x41
N_MASTER_SEL, N_STOP_ALL = 0x50, 0x51
N_SCENE = [0x52, 0x53, 0x54, 0x55, 0x56]
N_PAN, N_SEND_A, N_SEND_B, N_SEND_C = 0x57, 0x58, 0x59, 0x5A
N_PLAY, N_STOP, N_REC = 0x5B, 0x5C, 0x5D
N_UP, N_DOWN, N_RIGHT, N_LEFT = 0x5E, 0x5F, 0x60, 0x61
N_SHIFT, N_TAP, N_NUDGE_P, N_NUDGE_M = 0x62, 0x63, 0x64, 0x65

GREEN, GREEN_BLINK, RED, RED_BLINK, YELLOW, YELLOW_BLINK = 1, 2, 3, 4, 5, 6
RING_OFF, RING_SINGLE, RING_VOLUME, RING_PAN = 0, 1, 2, 3


def blink_of(number: int, on: int) -> int:
    """The velocity that blinks a button's LED, from the row's "on"
    velocity (the protocol table in the module docstring): on the clip
    grid the colour's blink is the colour + 1 (green 1 → 2, red 3 → 4,
    yellow 5 → 6); any other button has one blink, 2. Not hand-checked on
    the mk1."""
    return on + 1 if N_CLIP[0] <= number <= N_CLIP[-1] else 2


def filled_of(number: int, on: int) -> int | None:
    """The velocity for "something is here, not selected" (a bank pad whose
    slot holds a loadable patch that is not the loaded one): YELLOW on the
    clip grid, None on any other button — it has no third state — and None
    for a row whose "on" is already yellow, which would then show filled
    and selected alike. Yellow at velocity 5 is
    Akai's table; how it reads beside green on the mk1 is not hand-checked.
    Returning None here turns the third state off."""
    if N_CLIP[0] <= number <= N_CLIP[-1] and on not in (YELLOW, YELLOW_BLINK):
        return YELLOW
    return None


# The sequencer page's lights: a shade (routing.led_shade) →
# (its velocity on the clip grid, on any other button). "on" and "off" are
# the row's own `on` / `off`, and "held" is `filled_of`'s; these two are
# the page's: a step under the playhead (yellow), a step in a muted lane
# (red) — a scene button's muted lane blinks. Not hand-checked.
SHADE = {"hit": (YELLOW, 1), "muted": (RED, 2)}


def shade_of(number: int, shade: str) -> int | None:
    """The velocity for a page shade on this button (`SHADE`), or None for
    a shade the row's own `on` / `off` / `filled_of` draws."""
    v = SHADE.get(shade)
    if v is None:
        return None
    return v[0] if N_CLIP[0] <= number <= N_CLIP[-1] else v[1]



# Akai's names for the controls, for the panel ("track knob 3", "clip 4·2")
_NOTE_NAMES = {
    N_CLIPTRACK: "CLIP/TRACK", N_DEVICE_ON: "DEVICE ON/OFF", N_DEV_L: "device ◀",
    N_DEV_R: "device ▶", N_DETAIL: "DETAIL", N_QUANT: "QUANT", N_OVERDUB: "OVERDUB",
    N_METRO: "METRONOME", N_MASTER_SEL: "MASTER select", N_STOP_ALL: "STOP ALL CLIPS",
    N_PAN: "PAN", N_SEND_A: "SEND A", N_SEND_B: "SEND B", N_SEND_C: "SEND C",
    N_PLAY: "PLAY", N_STOP: "STOP", N_REC: "REC", N_UP: "▲", N_DOWN: "▼", N_RIGHT: "▶",
    N_LEFT: "◀", N_SHIFT: "SHIFT", N_TAP: "TAP TEMPO", N_NUDGE_P: "NUDGE +",
    N_NUDGE_M: "NUDGE −",
}
_TRACK_NOTES = {N_ARM: "rec-arm", N_SOLO: "solo", N_ACTIVATOR: "activator",
                N_SELECT: "track select", N_CLIPSTOP: "clip stop"}


def control_name(source: str) -> str | None:
    """Akai's name for the control a MIDI source names, or None when the
    source is not one of the APC40's ("cc:0:50" → "track knob 3",
    "note:1:56" → "clip 4·2", "note:0:98" → "SHIFT")."""
    kind, _, rest = source.partition(":")
    ch_s, _, num_s = rest.partition(":")
    try:
        num = int(num_s)
        ch = None if ch_s == "*" else int(ch_s)
    except ValueError:
        return None
    track = (ch or 0) + 1
    if kind == "cc":
        if num in DEVICE_KNOBS:
            return f"device knob {num - DEVICE_KNOBS[0] + 1}"
        if num in TRACK_KNOBS:
            return f"track knob {num - TRACK_KNOBS[0] + 1}"
        return {CC_FADER: f"track fader {track}", CC_MASTER: "MASTER fader",
                CC_XFADE: "crossfader", CC_CUE: "cue level"}.get(num)
    if kind == "note":
        if num in _TRACK_NOTES:
            return f"{_TRACK_NOTES[num]} {track}"
        if num in N_CLIP:
            return f"clip {N_CLIP.index(num) + 1}·{track}"
        if num in N_SCENE:
            return f"scene launch {N_SCENE.index(num) + 1}"
        return _NOTE_NAMES.get(num)
    return None


# ---------------------------------------------------------------- the layout
# Every control the protocol names, where it
# sits on the device, and a short glyph the panel prints wherever a
# control is named (the ROUTING rows, Learn, the on-screen desk,
# ui_desk.py). Akai's names ("track knob 3") stay for the tooltips.
#
#   K1–K8   track knobs (top right, two rows of four)
#   D1–D8   device knobs (right, below the bank select)
#   S1–S8   track faders   SM master fader   X crossfader   C cue level
#   Gr·c    the button field, row r · column c: rows 1–5 clip launch,
#           6 clip stop, 7 track select, 8 activator, 9 solo, 10 rec-arm;
#           column 9 is scene launch 1–5 · STOP ALL · MASTER select
#   B1–B22  the other buttons: PAN, SEND A–C; the eight device buttons;
#           PLAY, STOP, REC; ▲ ▼ ▶ ◀; TAP TEMPO, NUDGE −, NUDGE +
#   ⇧       SHIFT
#
# Positions are in a unit grid (x right, y down) that draws like the
# mk1's face: the button field and the faders on the left, one unit a
# column; the knobs, the bank select, the transport corner and the
# crossfader on the right. The picture is not hand-checked.


@dataclass(frozen=True)
class Control:
    """One physical control: its MIDI source (``cc:*:16`` for a knob that
    sends on any channel, ``note:3:53`` for a per-track button on channel
    3), its kind (knob, fader, button, grid), its glyph, and where it sits
    (x, y, w, h in layout units)."""

    source: str
    kind: str
    glyph: str
    x: float
    y: float
    w: float
    h: float

    @property
    def name(self) -> str:
        """Akai's name for it ("device knob 3")."""
        return control_name(self.source) or self.source


FIELD_ROWS = [*N_CLIP, N_CLIPSTOP, N_SELECT, N_ACTIVATOR, N_SOLO, N_ARM]   # G1… G10
FIELD_Y = [0.0, 1.0, 2.0, 3.0, 4.0, 5.3, 6.4, 7.6, 8.6, 9.6]               # a gap under the clips
OTHER_BUTTONS = [N_PAN, N_SEND_A, N_SEND_B, N_SEND_C,                      # B1–B4
                 N_CLIPTRACK, N_DEVICE_ON, N_DEV_L, N_DEV_R,               # B5–B8
                 N_DETAIL, N_QUANT, N_OVERDUB, N_METRO,                    # B9–B12
                 N_PLAY, N_STOP, N_REC,                                    # B13–B15
                 N_UP, N_DOWN, N_RIGHT, N_LEFT,                            # B16–B19
                 N_TAP, N_NUDGE_M, N_NUDGE_P]                              # B20–B22
RIGHT = 9.7        # the right-hand section's left edge


def _layout() -> list[Control]:
    out: list[Control] = []
    # the button field: eight track columns and the master column
    for r, (note, y) in enumerate(zip(FIELD_ROWS, FIELD_Y), 1):
        for c in range(1, 9):
            out.append(Control(f"note:{c - 1}:{note}", "grid", f"G{r}·{c}", c - 1, y, 1, 1))
    for r, note in enumerate(N_SCENE, 1):
        out.append(Control(f"note:0:{note}", "grid", f"G{r}·9", 8.2, FIELD_Y[r - 1], 1, 1))
    out.append(Control(f"note:0:{N_STOP_ALL}", "grid", "G6·9", 8.2, FIELD_Y[5], 1, 1))
    out.append(Control(f"note:0:{N_MASTER_SEL}", "grid", "G7·9", 8.2, FIELD_Y[6], 1, 1))
    out.append(Control(f"cc:0:{CC_CUE}", "knob", "C", 8.2, 7.9, 1, 1.4))
    # the faders, under their strips; the master under the master column
    for c in range(1, 9):
        out.append(Control(f"cc:{c - 1}:{CC_FADER}", "fader", f"S{c}", c - 1, 10.9, 1, 3.6))
    out.append(Control(f"cc:0:{CC_MASTER}", "fader", "SM", 8.2, 10.9, 1, 3.6))
    # the right-hand section, top down
    b = {n: f"B{i}" for i, n in enumerate(OTHER_BUTTONS, 1)}
    for k, cc in enumerate(TRACK_KNOBS):
        out.append(Control(f"cc:0:{cc}", "knob", f"K{k + 1}",
                           RIGHT + k % 4, 1.1 * (k // 4), 1, 1.1))
    for k, n in enumerate((N_PAN, N_SEND_A, N_SEND_B, N_SEND_C)):
        out.append(Control(f"note:0:{n}", "button", b[n], RIGHT + k, 2.35, 1, 0.75))
    # the bank select as a cross; TAP and NUDGE beside it; SHIFT under them
    for n, dx, dy in ((N_UP, 0.6, 3.35), (N_LEFT, 0.0, 4.05), (N_RIGHT, 1.2, 4.05),
                      (N_DOWN, 0.6, 4.75)):
        out.append(Control(f"note:0:{n}", "button", b[n], RIGHT + dx, dy, 0.8, 0.7))
    out.append(Control(f"note:0:{N_TAP}", "button", b[N_TAP], RIGHT + 2.2, 3.35, 1.8, 0.7))
    out.append(Control(f"note:0:{N_NUDGE_M}", "button", b[N_NUDGE_M], RIGHT + 2.2, 4.05, 0.9, 0.7))
    out.append(Control(f"note:0:{N_NUDGE_P}", "button", b[N_NUDGE_P], RIGHT + 3.1, 4.05, 0.9, 0.7))
    out.append(Control(f"note:0:{N_SHIFT}", "button", "⇧", RIGHT + 2.2, 4.75, 1.8, 0.7))
    for k, cc in enumerate(DEVICE_KNOBS):
        out.append(Control(f"cc:*:{cc}", "knob", f"D{k + 1}",
                           RIGHT + k % 4, 5.65 + 1.1 * (k // 4), 1, 1.1))
    for k, n in enumerate(OTHER_BUTTONS[4:12]):
        out.append(Control(f"note:0:{n}", "button", b[n],
                           RIGHT + k % 4, 7.95 + 0.75 * (k // 4), 1, 0.75))
    for k, n in enumerate((N_PLAY, N_STOP, N_REC)):
        out.append(Control(f"note:0:{n}", "button", b[n], round(RIGHT + k * 4 / 3, 3), 9.6,
                           1.333, 0.75))
    out.append(Control(f"cc:0:{CC_XFADE}", "fader", "X", RIGHT, 13.5, 4, 1.0))
    return out


LAYOUT: list[Control] = _layout()
LAYOUT_W = max(c.x + c.w for c in LAYOUT)
LAYOUT_H = max(c.y + c.h for c in LAYOUT)
_BY_SOURCE = {c.source: c for c in LAYOUT}


def _parse(source: str) -> tuple[str, str, int] | None:
    kind, _, rest = source.partition(":")
    ch, _, num = rest.partition(":")
    try:
        return kind, ch, int(num)
    except ValueError:
        return None


def controls(source: str) -> list[Control]:
    """The layout's controls a MIDI source names: one for a one-channel
    row, one for an any-channel row on a knob that has one (``cc:*:48`` is
    K1), every track's for an any-channel row on a per-track control
    (``note:*:53`` is the whole first clip row); none for a source the
    APC40 does not send."""
    c = _BY_SOURCE.get(source)
    if c is not None:
        return [c]
    parsed = _parse(source)
    if parsed is None:
        return []
    kind, ch, num = parsed
    out = []
    for c in LAYOUT:
        k2, c2, n2 = _parse(c.source) or ("", "", -1)
        if k2 == kind and n2 == num and (ch == "*" or c2 == "*" or c2 == ch):
            out.append(c)
    return out


def glyph(source: str) -> str | None:
    """The glyph of the control a MIDI source names ("cc:*:16" → "D1",
    "cc:0:16" → "D1", "note:3:53" → "G1·4"), None for a source the APC40
    does not send; an any-channel row on a per-track control names the
    row ("note:*:53" → "G1·*")."""
    cs = controls(source)
    if len(cs) == 1:
        return cs[0].glyph
    if not cs:
        return None
    g = cs[0].glyph
    return g.split("·")[0] + "·*" if "·" in g else g.rstrip("0123456789") + "*"


def named(source: str) -> str | None:
    """A control in the words a message uses: the glyph, then Akai's name
    ("D3 (device knob 3)"), or None when the APC40 has no such control."""
    cs = controls(source)
    if not cs:
        return None
    if len(cs) > 1:
        return f"{glyph(source)} (every track)"
    return f"{cs[0].glyph} ({cs[0].name})"


# The desk's FINE button: (note, channel) of
# SEND B, free on both layers and outside the sequencer page's shadow,
# between the track knobs and the device knobs. Held, every knob moves its
# param a tenth as far (midi.FINE_DIV); its LED is lit while held. It is
# the adapter's, not a row of `apc40.DEFAULT_MAP` (midi.MidiIO reads it, `desk.fine`
# carries the state) — so a meta.desk written before it has it too —
# and it stands down on a desk whose table puts any row on SEND B
FINE: tuple[int, int] = (N_SEND_B, 0)
