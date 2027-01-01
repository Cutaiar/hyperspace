"""The two decks and the crossfade between them: the meta controller's, on GRAPH's head.

Which deck is on air and how far the fader is across are one thing for the
whole app, like the clock and the recorder. So the decks' block sits on the
head beside theirs (`ui_graph._head`), as tall as they are, `BLOCK_W` ×
`BLOCK_H`:

  ┌──────────┐ ┌──────────┐ ┌──────┐
  │ DECK 1 ● │ │ DECK 2   │ │  ⇄   │
  │          │ │          │ ├──────┤
  │  on air  │ │ off air  │ │ 2.00 │
  │          │ │          │ ├──────┤
  │ ▬▬▬▬▬▬▬▬ │ │ ▬▬▬▬▬▬▬▬ │ │  ⎘   │
  └──────────┘ └──────────┘ └──────┘
  ( ●━━━━━━━━━━━━━━━━━━━━━━━  0.00 )

- a **tile** each deck (`tile`), deck 1 at the fader's left end and deck 2
  at its right: its name, whether it is on air (a dot in its corner beside
  the words), and along its foot how much of the mix it is. It is lit solid
  red while it is the one the panel shows, and a click on the other moves
  the panel there, as Tab does (`ui_nav`'s ``ui.deck.other``; `deck_for`). Both tiles are one width whatever they say, so the fader
  under them never moves as the words change;
- the **rail** (`rail`): **fade** runs the crossfader to the far end (lit
  while it runs) over the **seconds** under it (``output.xfade_s``), and
  **copy** puts the look on air onto the deck off air (`copy_on_air`);
- the **fader** (`fader_row`, ``output.xfade``), under both, from deck 1's
  tile to deck 2's.

With no ``output.xfade`` (a panel with no outputs) the tiles stand alone.
Nothing is drawn with no meta controller (`PanelClient.decks`).

The block reads the decks through the panel's client (`ui_client`,
`surface.onair.decks`) and writes commands: ``crossfade``, ``copy_on_air``,
and through the caller's `to` the ``point`` that moves the panel.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from imgui_bundle import imgui

from . import ui, ui_block, ui_client, ui_kit
from .surface import Command

TILE_W = 78.0         # a deck's tile, px
TILE_GAP = 6.0        # px between the two tiles
BLOCK_H = ui_block.BLOCK_H
RAIL_W = 56.0         # the rail: what the seconds' value box needs
RAIL_GAP = ui_block.RAIL_GAP
RAIL_STEP_GAP = ui_block.RAIL_STEP_GAP
TILES_W = 2 * TILE_W + TILE_GAP
BLOCK_W = TILES_W + RAIL_GAP + RAIL_W
FADER_GAP = ui_block.FOOT_GAP     # px between the tiles and the fader's row
PAD_ROUND = ui_block.PAD_ROUND
PAD_INSET = ui_block.PAD_INSET
AIR_PX = 16.0         # "on air" / "off air" on a tile
DOT_R = 3.5           # the on-air dot in a tile's corner
SEG_H = ui_block.SEG_H            # the mix bar along a tile's foot

XFADE = "output.xfade"
XFADE_S = "output.xfade_s"
FADE_LABEL = "fade"
COPY_LABEL = "copy on air to off air"
COPY_TIP = ("Replace the deck off air with the look on air, running from where it is now, so "
            "the two are one until someone touches either. The deck on air does not move. "
            "One undo step on the deck off air.")
FADE_TIP = ("Run the crossfader to the far end over the seconds under this. A hand on the "
            "desk's crossfader ends it there. Fading into an empty deck is black. X does it too.")


def now(panel) -> dict[str, Any] | None:
    """The decks as the panel's client reads them this frame
    (`PanelClient.decks`); None: no client, or no meta controller."""
    c = ui_client.of(panel)
    return None if c is None else c.decks()


def _client(panel) -> ui_client.PanelClient:
    got = ui_client.of(panel)
    if got is None:
        raise RuntimeError("the decks block reads and writes through the panel's client")
    return got


def shown(panel) -> bool:
    """Are there decks to draw."""
    return now(panel) is not None


def has_fader(panel) -> bool:
    """Is there a crossfader between the decks (``output.xfade``)."""
    c = ui_client.of(panel)
    return c is not None and c.describe(XFADE) is not None


def block_w(panel) -> float:
    """The block's width: the tiles and the rail, the tiles alone with no fader."""
    return BLOCK_W if has_fader(panel) else TILES_W


def deck_words(name: str, on: bool) -> str:
    """A deck's words: "deck 1 · on air", "deck 2 · off air"."""
    return f"{name} · {air_words(on)}"


def air_words(on: bool) -> str:
    return "on air" if on else "off air"


def share(i: int, x: float) -> float:
    """How much of the mix deck `i` (0 or 1) is with the fader at `x` (0 deck 1
    alone, 1 deck 2 alone)."""
    x = min(max(float(x), 0.0), 1.0)
    return x if i else 1.0 - x


WHICH = ("other", "on_air", "off_air")    # what `deck_for` can be asked for


def deck_for(decks: dict[str, Any], which: str) -> int | None:
    """The number (1 or 2) of the deck `which` names among `decks` (the
    client's read) — the ``other`` one than the panel shows, the one
    ``on_air`` or the one ``off_air`` — or None when the panel is on it
    already."""
    for i, d in enumerate(decks["decks"]):
        want = {"other": not d["yours"], "on_air": d["on_air"],
                "off_air": not d["on_air"]}[which]
        if want:
            return None if d["yours"] else i + 1
    return None


def deck_tip(name: str, on: bool, shown: bool) -> ui.Tip:
    """A deck tile's hover as a structured card: the deck `name` and
    whether it is `on` air as the title, what off air means, who the
    controllers play and where the loads land as separated lines. `shown`:
    the deck is the one this panel shows."""
    return ui.Tip(
        eyebrow="deck",
        title=f"{name} is {air_words(on)}",
        summary=("This is the deck this panel shows and edits." if shown
                 else "Click: this panel shows and edits it."),
        lines=(
            ("Off air: what it holds reaches no room until the crossfader brings it up, "
             "and the canvas is framed red while you are on it."),
            "Controllers go where their players' duties say, whichever you look at.",
            ("Loads: a pad or an F-key loads the deck off air; open on the head's patch card loads "
             "there too, and new makes its patch on the deck this panel shows."),
        ),
        facts=(ui.Fact("air", air_words(on), "live" if on else "warn"),))


def block(panel, to: Callable[[int], None]) -> None:
    """The tiles, the rail and the fader under them from the cursor. `to` is
    called with a deck's number (1 or 2) when the tile of a deck the panel
    is not on is clicked."""
    decks = now(panel)
    if decks is None:
        return
    fader = has_fader(panel)
    xfade = _client(panel).view(XFADE) if fader else None
    x = xfade.norm if xfade is not None else None
    imgui.begin_group()
    for i in (0, 1):
        if i:
            imgui.same_line(0.0, TILE_GAP)
        if tile(decks, i, x):
            to(i + 1)
    if fader:
        imgui.same_line(0.0, RAIL_GAP)
        rail(panel, decks)
        imgui.dummy(imgui.ImVec2(0.0, FADER_GAP - imgui.get_style().item_spacing.y))
        fader_row(panel)
    imgui.end_group()


def _face(role: str):
    return ui._FONTS.get(role) or imgui.get_font()


# ---------------------------------------------------------------- a deck's tile

def tile(decks: dict[str, Any], i: int, x: float | None) -> bool:
    """Deck `i` of `decks` (the client's read) as a tile, the fader at `x`
    (None: no fader, no mix bar). True on a click while the panel shows the
    other deck."""
    d = decks["decks"][i]
    name, on, lit = d["name"], d["on_air"], d["yours"]
    pos = imgui.get_cursor_screen_pos()
    hit = imgui.invisible_button(f"{deck_words(name, on)}##graph.deck.{i}",
                                 imgui.ImVec2(TILE_W, BLOCK_H))
    hot = imgui.is_item_hovered()
    dl = imgui.get_window_draw_list()
    lo, hi = pos, imgui.ImVec2(pos.x + TILE_W, pos.y + BLOCK_H)
    dl.add_rect_filled(lo, hi, ui.u32(ui.RED if lit else ui_block.SURFACE), PAD_ROUND)
    edge = ui.RED if lit else (ui_block.HOT_EDGE if hot else ui.LINE)
    dl.add_rect(lo, hi, ui.u32(edge), PAD_ROUND, 1.5)
    sub = ui.TEXT if lit else ui.DIM
    micro = _face("micro")
    x0, y0 = pos.x + PAD_INSET.x, pos.y + PAD_INSET.y
    inner = TILE_W - 2 * PAD_INSET.x
    dl.add_text(micro, ui.FONT_MICRO, imgui.ImVec2(x0, y0), ui.u32(sub), name.upper())
    if on:                                  # the dot: this deck is what the room sees
        dl.add_circle_filled(imgui.ImVec2(x0 + inner - DOT_R, y0 + ui.FONT_MICRO / 2 + 1),
                             DOT_R, ui.u32(ui.TEXT if lit else ui.RED))
    words, face = air_words(on), _face("ui")
    imgui.push_font(face, AIR_PX)
    tw = imgui.calc_text_size(words).x
    imgui.pop_font()
    dl.add_text(face, AIR_PX,
                imgui.ImVec2(pos.x + (TILE_W - tw) / 2, pos.y + (BLOCK_H - AIR_PX) / 2 + 1),
                ui.u32(ui.TEXT if on or lit else ui.DIM), words)
    if x is not None:                       # how much of the mix this deck is
        sy = pos.y + BLOCK_H - PAD_INSET.y - SEG_H
        dl.add_rect_filled(imgui.ImVec2(x0, sy), imgui.ImVec2(x0 + inner, sy + SEG_H),
                           ui.u32(ui_block.PRESSED_SEG if lit else ui.LINE), SEG_H / 2)
        w = inner * share(i, x)
        if w >= SEG_H:
            dl.add_rect_filled(imgui.ImVec2(x0, sy), imgui.ImVec2(x0 + w, sy + SEG_H),
                               ui.u32(ui.TEXT), SEG_H / 2)
    if hot:
        ui.tooltip(deck_tip(name, on, lit))
    return bool(hit) and not lit


# ---------------------------------------------------------------- the rail

def rail(panel, decks: dict[str, Any]) -> None:
    """Fade, the seconds it runs over, copy: stacked down the tiles' right,
    each a third of their height."""
    client = _client(panel)
    pos = imgui.get_cursor_screen_pos()
    h = (BLOCK_H - 2 * RAIL_STEP_GAP) / 3
    size = imgui.ImVec2(RAIL_W, h)
    imgui.begin_group()
    if ui_kit.ready():
        hit = ui.chip(f"{FADE_LABEL}##graph.fade", size, lit=decks["fading"],
                      icon="arrow_left_right")
    else:                                   # no icon to draw: the word, lit
        hit = ui.lit_chip(f"{FADE_LABEL}##graph.fade", decks["fading"], ui.TEXT, size)
    if hit:
        client.send(Command("crossfade"), label="crossfade")
    if imgui.is_item_hovered():
        ui.tooltip(FADE_TIP)
    fh = imgui.get_frame_height()
    imgui.set_cursor_screen_pos(
        imgui.ImVec2(pos.x, pos.y + h + RAIL_STEP_GAP + max((h - fh) / 2, 0.0)))
    if client.describe(XFADE_S) is not None:
        panel._slider(XFADE_S, RAIL_W)
    imgui.set_cursor_screen_pos(imgui.ImVec2(pos.x, pos.y + 2 * (h + RAIL_STEP_GAP)))
    if ui.chip(f"{COPY_LABEL}##graph.copy", size, icon="clipboard_paste"):
        copy_on_air(panel)
    if imgui.is_item_hovered():
        ui.tooltip(COPY_TIP)
    imgui.end_group()


def copy_on_air(panel) -> None:
    """The rail's copy, the client's ``copy_on_air``: said on the status line when
    it lands, with what the deck lacked (`ui_client.PanelClient.note`, `warn`).
    Refused while the deck off air is in the picture, in the engine's words. A look
    that will not land is said, and the panel goes on: a refused load leaves that
    deck as it was, and its step, with nothing to put back, closes empty."""
    client = ui_client.of(panel)
    if client is None:
        return

    def heard(reply) -> None:
        if not reply.ok:
            client.warn(reply.refusal.words if reply.refusal is not None else "not copied")
            return
        got = reply.results[0] if reply.results else {}
        said, missing = got.get("said", ""), got.get("missing") or []
        if not got.get("copied", True):
            client.warn(said)
        elif missing:
            client.warn(f"{said}; {len(missing)} id(s) it lacks: " + ", ".join(missing[:4]))
        else:
            client.note(said)

    client.send(Command("copy_on_air"), label="copy on air", heard=heard)


# ---------------------------------------------------------------- the fader

def fader_row(panel) -> None:
    """``output.xfade`` under the tiles and the rail, the block's width: its
    left end deck 1's, its right end deck 2's."""
    panel._slider(XFADE, BLOCK_W)
