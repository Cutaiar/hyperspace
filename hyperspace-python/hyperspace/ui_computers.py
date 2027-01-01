"""The SYSTEM section's "Other computers": what is plugged into another computer plays here once the
two are paired (`computers`).

With none paired it says so in a line and offers **Pair a computer**. While a code is shown, the
code stands large on a card, over what to type at the other computer and how long it is good.
Each computer paired has a card: its name, whether it is here now, what it brings, and **Forget**,
which asks first, since in a show it takes those controls away.

Everything drawn is the status read's ``computers``; the buttons send the ``computers`` verb. Ids:
``##computers.pair``, ``##computers.stop``, ``##computers.forget.<name>`` and, in what that opens,
``##computers.sure.<name>``."""

from __future__ import annotations

from typing import Any

from imgui_bundle import imgui

from .surface.commands import Command

CODE_PX = 34.0
IDLE = "Controllers, Kinects and sound inputs plugged into another computer can play here."
TIP = ("The two find each other by a code, once. After that what the other sends is encrypted, and it "
       "can play this engine but not command it. Use a cable where a delay matters.")
FORGET = "What is plugged into it stops playing here, until it is paired again."


def do(panel, what: str, key: str = "") -> None:
    from . import ui_client
    c = ui_client.of(panel)
    if c is not None:
        c.send(Command("computers", "", {"do": what, **({"key": key} if key else {})}), label=f"computers {what}")


def spaced(code: str) -> str:
    return f"{code[:3]} {code[3:]}"


def clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def brings(sources: list[str]) -> str:
    return " · ".join(sources) if sources else "nothing plugged in there that plays here"


def _code(c: dict[str, Any]) -> None:
    """The code's card."""
    from . import ui
    from . import ui_system as s
    dl, x, y, w = s._block()
    inner = w - 2 * s.PAD
    code, left = spaced(c["code"]), f"good for {clock(c['left'])}"
    what = f"On the other computer: hyperspace sources pair {c['host']} {c['code']}"
    ch = s.measure(code, "num", CODE_PX).y
    h = s.PAD + ch + s.TIGHT + s.measure(what, "ui", s.TEXT_PX, inner).y + s.PAD
    s.card(dl, x, y, x + w, y + h, ui.CARD_EDGE)
    s.put(dl, x + s.PAD, y + s.PAD, code, "num", CODE_PX, ui.TEXT)
    lw = s.measure(left, "ui", s.TEXT_PX)
    s.put(dl, x + w - s.PAD - lw.x, y + s.PAD + (ch - lw.y) / 2, left, "ui", s.TEXT_PX, ui.SOFT)
    s.put(dl, x + s.PAD, y + s.PAD + ch + s.TIGHT, what, "ui", s.TEXT_PX, ui.SOFT, inner)
    s._advance(w, h)


def _one(panel, one: dict[str, Any]) -> None:
    """A paired computer's card, its Forget at the right of it."""
    from . import ui
    from . import ui_system as s
    name, here = one["name"], bool(one["sources"])
    dl, x, y, w = s._block()
    at = imgui.get_cursor_pos()
    bw = ui.chip_w("Forget")
    bh = imgui.get_frame_height()
    inner = w - 2 * s.PAD - bw - s.GAP
    word, ink, ground = ("here", ui.GOOD, ui.GOOD_BG) if here else ("away", ui.SOFT, ui.CARD_TRACK)
    what = brings(one["sources"]) if here else "not running, or not on this network"
    cs = s.chip_size(word)
    top = max(s.measure(name, "bold", s.ROLE_PX).y, cs.y)
    h = max(s.PAD + top + s.TIGHT + s.measure(what, "ui", s.TEXT_PX, inner).y + s.PAD, bh + 2 * s.PAD)
    s.card(dl, x, y, x + w, y + h, ui.CARD_EDGE)
    said = s.fit(name, "bold", s.ROLE_PX, inner - cs.x - s.GAP)
    s.put(dl, x + s.PAD, y + s.PAD, said, "bold", s.ROLE_PX, ui.TEXT)
    s.chip(dl, x + s.PAD + s.measure(said, "bold", s.ROLE_PX).x + s.GAP, y + s.PAD + (top - cs.y) / 2, word, ink, ground)
    s.put(dl, x + s.PAD, y + s.PAD + top + s.TIGHT, what, "ui", s.TEXT_PX, ui.TEXT if here else ui.SOFT, inner)
    imgui.set_cursor_pos(imgui.ImVec2(at.x + w - s.PAD - bw, at.y + (h - bh) / 2))
    popup = f"##computers.ask.{one['key']}"
    if ui.chip(f"Forget##computers.forget.{name}"):
        imgui.open_popup(popup)
    if imgui.begin_popup(popup):
        imgui.text(f"Forget {name}?")
        imgui.text_colored(ui.SOFT, FORGET)
        if ui.chip(f"Forget {name}##computers.sure.{name}"):
            do(panel, "forget", one["key"])
            imgui.close_current_popup()
        imgui.end_popup()
    imgui.set_cursor_pos(at)
    s._advance(w, h)


def section(panel, st: dict) -> None:
    from . import ui
    from . import ui_system as s
    c = st.get("computers")
    if c is None:
        return
    s.heading("Other computers", tip=TIP)
    for one in c["paired"]:
        _one(panel, one)
    if c["code"]:
        _code(c)
        if ui.chip("Stop pairing##computers.stop"):
            do(panel, "stop")
    else:
        if not c["paired"]:
            s._plain(IDLE)
        if ui.chip("Pair a computer##computers.pair"):
            do(panel, "pair")
        if imgui.is_item_hovered():
            ui.tooltip(TIP)
    if c["error"]:
        s._plain(c["error"], ui.CAUTION_TEXT)
