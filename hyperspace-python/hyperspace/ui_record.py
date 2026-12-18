"""The recorder's controls (media/record.py): the meta controller's, on GRAPH's head.

Recording is one thing for the whole app, like the clock: output 1 to a
file, whatever patch is loaded and whatever the side pane shows. So its
block sits on the head between the decks' and the clock's
(`ui_graph._head`), as tall as they are, `BLOCK_W` × `BLOCK_H`:

  ┌────────────────┐ ┌────┐
  │ REC      60 fps│ │9:16│
  │                │ │    │
  │      (●)       │ ├────┤
  │                │ │ ♪  │
  └────────────────┘ └────┘
    saved reel-….mp4 (00:42)

- the **pad** (`pad`) is ``record.on``: a click starts, another stops.
  Idle it shows the record disc and the preset's frame rate. Recording, its
  border and the dot beside REC pulse red (`pulse`, once a second), the
  time runs in its middle and its corner says the frame rate the file is
  getting, in the warning colour once a frame was dropped (the line says
  how many). Its hover says
  where the file goes, the line and the crop;
- the **rail** (`rail`): the **preset** (its shape, ``9:16``) and the
  **sound** (lit when the recording takes one) for the next recording;
  each opens its choices. Both are shut while it records;
- the **line** (`line_row`), under both: what it records now, else what
  the last recording came to, cut to fit, whole on the pad's hover; in the
  warning colour when it is an error.

The pad stands for its param: a right-click opens the param's menu (Learn,
Unbind) and a learn frames it. Nothing is drawn without a recorder
(`PanelClient.recorder`, a panel built without app.py).

The block reads the recorder through the panel's client (`ui_client`,
`surface.media.recorder`) and writes commands: start and stop a ``set`` of
``record.on``, the preset and the sound ``record_as``.
"""

from __future__ import annotations

import math
import re
from typing import Any

from imgui_bundle import imgui

from . import ui, ui_block, ui_client, ui_kit
from .surface import Command

PAD_W = 116.0         # the pad, px
BLOCK_H = ui_block.BLOCK_H
RAIL_W = ui_block.RAIL_W
RAIL_GAP = ui_block.RAIL_GAP
RAIL_STEP_GAP = ui_block.RAIL_STEP_GAP
BLOCK_W = PAD_W + RAIL_GAP + RAIL_W
LINE_H = ui_block.FOOT_H      # the line's row under the pad and the rail
LINE_GAP = ui_block.FOOT_GAP
PAD_ROUND = ui_block.PAD_ROUND
PAD_INSET = ui_block.PAD_INSET
TIME_PX = 28.0        # the running time on the pad
DISC_R = 11.0         # the record disc, idle
RING_R = 17.0         # …and the ring around it
DOT_R = 3.5           # the dot beside REC while it records
DOT_GAP = 5.0         # px between the dot and REC
PULSE_LOW = 0.25      # the pulse's dimmest, of 1
TINT = 0.14           # how much red the pad's ground takes while it records

ON = "record.on"
PRESET = "record.preset"      # the rail's imgui ids: neither is a param
AUDIO = "record.audio"
PRESET_POPUP = "##record.presets"
AUDIO_POPUP = "##record.sounds"
PAD_TIP = ("Record output 1 to {folder} at {label}, {w}×{h}, {fps} fps, H.264 with the "
           "chosen sound. Click to start, click to stop. A key or a desk can learn record.on.")
PRESET_TIP = "The next recording's shape: {label}, {w}×{h}, {fps} fps"
AUDIO_TIP = ("The sound a recording takes, now {now}: AUDIO's pick, a source the device "
             "registry has, or any input device (BlackHole for what this Mac plays). More than "
             "two channels: the first two.")


def now(panel) -> dict[str, Any] | None:
    """The recorder as the panel's client reads it this frame
    (`PanelClient.recorder`); None: no client, or no recorder."""
    c = ui_client.of(panel)
    return None if c is None else c.recorder()


def _client(panel) -> ui_client.PanelClient:
    got = ui_client.of(panel)
    if got is None:
        raise RuntimeError("the record block reads and writes through the panel's client")
    return got


def shown(panel) -> bool:
    """Is there a recorder to draw."""
    return now(panel) is not None


def pulse(elapsed: float) -> float:
    """How bright the recording's red is `elapsed` s in: 1 on each whole
    second, `PULSE_LOW` half a second later, smoothly between."""
    return PULSE_LOW + (1.0 - PULSE_LOW) * (0.5 + 0.5 * math.cos(2.0 * math.pi * elapsed))


def ratio(size) -> str:
    """A preset's shape in words: ``9:16`` for 1080×1920."""
    w, h = int(size[0]), int(size[1])
    g = math.gcd(w, h) or 1
    return f"{w // g}:{h // g}"


def trouble(rec: dict[str, Any]) -> bool:
    """Does the recorder's line say an error."""
    return rec["line"].startswith("error")


def corner_words(rec: dict[str, Any]) -> str:
    """The pad's corner: the frame rate the file gets while it records, else
    the preset's."""
    return f"{rec['fps']:.0f} fps" if rec["on"] else f"{rec['preset']['fps']} fps"


def block(panel) -> None:
    """The pad, its rail and the line under them from the cursor."""
    rec = now(panel)
    if rec is None:
        return
    imgui.begin_group()
    pad(panel, rec)
    imgui.same_line(0.0, RAIL_GAP)
    rail(panel, rec)
    imgui.dummy(imgui.ImVec2(0.0, LINE_GAP - imgui.get_style().item_spacing.y))
    line_row(rec, BLOCK_W)
    imgui.end_group()


def _face(role: str):
    return ui._FONTS.get(role) or imgui.get_font()


def _fade(c: imgui.ImVec4, a: float) -> imgui.ImVec4:
    return imgui.ImVec4(c.x, c.y, c.z, c.w * a)


def _mix(a: imgui.ImVec4, b: imgui.ImVec4, t: float) -> imgui.ImVec4:
    return imgui.ImVec4(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t,
                        a.z + (b.z - a.z) * t, 1.0)


# ---------------------------------------------------------------- the pad

def pad(panel, rec: dict[str, Any]) -> None:
    """``record.on`` as the pad (see the module docstring)."""
    client = _client(panel)
    p = client.view(ON)
    pos = imgui.get_cursor_screen_pos()
    lit = rec["recording"]
    if imgui.invisible_button(f"rec##{ON}", imgui.ImVec2(PAD_W, BLOCK_H)):
        client.send(Command("set", ON, {"on": not lit}), label="Stop" if lit else "Record")
    hot, held = imgui.is_item_hovered(), imgui.is_item_active()
    glow = pulse(rec["elapsed"]) if rec["on"] else 1.0
    dl = imgui.get_window_draw_list()
    lo, hi = pos, imgui.ImVec2(pos.x + PAD_W, pos.y + BLOCK_H)
    ground = _mix(ui_block.SURFACE, ui.RED, TINT if lit else 0.0)
    dl.add_rect_filled(lo, hi, ui.u32(ground), PAD_ROUND)
    if lit:
        edge = _mix(ui.LINE, ui.RED, glow)
    else:
        edge = ui_block.HOT_EDGE if hot else ui.LINE
    dl.add_rect(lo, hi, ui.u32(edge), PAD_ROUND, 1.5)
    micro = _face("micro")
    x0, y0 = pos.x + PAD_INSET.x, pos.y + PAD_INSET.y
    inner = PAD_W - 2 * PAD_INSET.x
    tx = x0
    if lit:                                 # the dot: the recording's light
        cy = y0 + ui.FONT_MICRO / 2 + 1
        dl.add_circle_filled(imgui.ImVec2(x0 + DOT_R, cy), DOT_R, ui.u32(_fade(ui.RED, glow)))
        tx += 2 * DOT_R + DOT_GAP
    dl.add_text(micro, ui.FONT_MICRO, imgui.ImVec2(tx, y0), ui.u32(ui.TEXT if lit else ui.DIM),
                "REC")
    words = corner_words(rec)
    imgui.push_font(micro, ui.FONT_MICRO)
    ww = imgui.calc_text_size(words).x
    imgui.pop_font()
    warn = rec["on"] and bool(rec["dropped"])
    dl.add_text(micro, ui.FONT_MICRO, imgui.ImVec2(x0 + inner - ww, y0),
                ui.u32(ui.WARN if warn else ui.DIM), words)
    cx, cy = pos.x + PAD_W / 2, pos.y + BLOCK_H / 2 + ui.FONT_MICRO / 2
    if rec["on"]:
        num, text = _face("num"), rec["time"]
        imgui.push_font(num, TIME_PX)
        tw = imgui.calc_text_size(text).x
        imgui.pop_font()
        dl.add_text(num, TIME_PX, imgui.ImVec2(cx - tw / 2, cy - TIME_PX / 2), ui.u32(ui.TEXT),
                    text)
    else:
        r = DISC_R - (1.5 if held else 0.0)
        dl.add_circle(imgui.ImVec2(cx, cy), RING_R, ui.u32(ui.DIM if hot or lit else ui.LINE),
                      0, 1.5)
        dl.add_circle_filled(imgui.ImVec2(cx, cy), r, ui.u32(ui.RED))
    if hot:
        q = rec["preset"]
        tip = PAD_TIP.format(folder=rec["folder"], label=q["label"], w=q["size"][0],
                             h=q["size"][1], fps=q["fps"])
        ui.tooltip("\n".join(s for s in (tip, rec["line"], rec["crop"]) if s))
    if p is not None:
        panel._ctx(p)
        panel._learn_frame(p)


# ---------------------------------------------------------------- the rail

def rail(panel, rec: dict[str, Any]) -> None:
    """The preset over the sound, each half the pad's height; shut while it
    records."""
    pos = imgui.get_cursor_screen_pos()
    h = (BLOCK_H - RAIL_STEP_GAP) / 2
    size = imgui.ImVec2(RAIL_W, h)
    imgui.begin_group()
    imgui.begin_disabled(rec["recording"])
    _preset_chip(panel, rec, size)
    imgui.set_cursor_screen_pos(imgui.ImVec2(pos.x, pos.y + h + RAIL_STEP_GAP))
    _audio_chip(panel, rec, size)
    imgui.end_disabled()
    imgui.end_group()


def _preset_chip(panel, rec: dict[str, Any], size) -> None:
    """The preset's shape; a click opens every preset to pick from."""
    client, p = _client(panel), rec["preset"]
    imgui.push_font(_face("micro"), ui.FONT_MICRO)
    if ui.chip(f"{ratio(p['size'])}##{PRESET}", size):
        imgui.open_popup(PRESET_POPUP)
    imgui.pop_font()
    if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip(PRESET_TIP.format(label=p["label"], w=p["size"][0], h=p["size"][1],
                                     fps=p["fps"]))
    if imgui.begin_popup(PRESET_POPUP):
        ui._micro("preset")
        for q in rec["presets"]:
            words = f"{q['label']}  {q['size'][0]}×{q['size'][1]} {q['fps']}"
            if imgui.selectable(f"{words}##{PRESET}.{q['key']}", q["key"] == p["key"])[0]:
                client.send(Command("record_as", "", {"preset": q["key"]}), label=q["label"])
        imgui.end_popup()


def _audio_chip(panel, rec: dict[str, Any], size) -> None:
    """The sound: lit words (an icon on the kit) when the recording takes
    one; a click opens every sound to pick from."""
    client, sound = _client(panel), bool(rec["audio"])
    color = ui.TEXT if sound else ui_block.ACCENT
    if ui_kit.ready():
        hit = ui.chip(f"sound##{AUDIO}", size, icon="audio_lines", color=color)
    else:
        imgui.push_font(_face("micro"), ui.FONT_MICRO)
        imgui.push_style_color(imgui.Col_.text, color)
        hit = ui.chip(f"snd##{AUDIO}", size)
        imgui.pop_style_color()
        imgui.pop_font()
    if hit:
        imgui.open_popup(AUDIO_POPUP)
    if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip(AUDIO_TIP.format(now=rec["audio_label"]))
    if imgui.begin_popup(AUDIO_POPUP):
        ui._micro("sound")
        for key, text in rec["audio_choices"]:
            if imgui.selectable(f"{text}##{AUDIO}.{key}", key == rec["audio"])[0]:
                client.send(Command("record_as", "", {"audio": key}), label=text)
        imgui.end_popup()


# ---------------------------------------------------------------- the line

SAVED = re.compile(r"saved .* \((\d[\d:]*)\)")


def line_words(rec: dict[str, Any]) -> str:
    """The row's words: the recorder's line less what the pad already says
    (``REC``, the time, the frame rate) while it records; a saved file by
    its length alone (the hover names it); with nothing left to say, the
    sound the recording takes."""
    line = rec["line"]
    if rec["on"] and not trouble(rec):
        line = " · ".join(line.split(" · ")[2:])
    if not line:
        return rec["audio_label"]
    if (m := SAVED.fullmatch(line)) is not None:
        return f"saved {m.group(1)}"
    return line


def line_row(rec: dict[str, Any], width: float) -> None:
    """What it records now, else what the last recording came to, centred
    in `width` and cut to fit."""
    pos = imgui.get_cursor_screen_pos()
    imgui.push_font(_face("micro"), ui.FONT_MICRO)
    words = ui.fit_text(line_words(rec), width)
    tw = imgui.calc_text_size(words).x
    imgui.pop_font()
    col = ui.WARN if trouble(rec) else ui.DIM
    imgui.get_window_draw_list().add_text(
        _face("micro"), ui.FONT_MICRO,
        imgui.ImVec2(pos.x + (width - tw) / 2, pos.y + (LINE_H - ui.FONT_MICRO) / 2 - 1),
        ui.u32(col), words)
    imgui.dummy(imgui.ImVec2(width, LINE_H))
