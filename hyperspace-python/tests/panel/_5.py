"""Rigs and helpers this part's on-screen pad and control-window tests share: a pad read the way
`gamepad.Pad` is, the window's draw recorded, and a pad window over a stand-in node desk."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from imgui_bundle import imgui
from support.ui_shell import frame

from hyperspace import devices, gamepad, node_desk, ui_pad

ROLE = "pad"
AT_REST = (0.0, 0.0, 0.0, 0.0, -1.0, -1.0)


class LivePad:
    """A pad the way `gamepad.Pad` is read: buttons down, a hat mask, the six lanes."""

    def __init__(self, down=(), hat=0, lanes=None):
        self.on = True
        self.source = "glfw"
        self._down = {gamepad.BUTTONS[n] for n in down}
        self.hat = hat
        self._lanes = list(lanes if lanes is not None else gamepad.AXIS_RESTS)

    def down(self, b: int) -> bool:
        return b in self._down

    def lanes(self) -> list[float]:
        return self._lanes


class StandIn(gamepad.Pad):
    """A real `Pad` whose frames are scripted, and whose model is the test's."""

    def __init__(self, model=None):
        super().__init__()
        self.source = "usb"
        self.model = model
        self.frame()

    def poll(self, dt=0.0):
        pass

    def frame(self, axes=AT_REST, held=(), hat=0):
        self.prev_buttons, self.prev_hat = self.buttons, self.hat
        self.buttons = [1 if i in held else 0 for i in range(gamepad.N_BUTTONS)]
        self.hat = hat
        self.axes = list(axes)


def edge_pad():
    """An Edge read from the real Bluetooth bytes, polled long enough for its tilt to settle."""
    tape = Path(__file__).resolve().parents[1] / "fixtures" / "pads" / "edge-bt-excerpt.jsonl"
    pad = gamepad.Pad(tape=str(tape))
    for _ in range(30):
        pad.poll(1 / 60)
    return pad


class _Ink:
    """The window's draw list, recording the text drawn through it."""

    def __init__(self, dl, texts):
        self._dl, self._texts = dl, texts

    def add_text(self, pos, col, text):
        self._texts.append(text)
        return self._dl.add_text(pos, col, text)

    def __getattr__(self, name):
        return getattr(self._dl, name)


def pad_frames(rig, monkeypatch, n=3) -> dict:
    """Draw `n` frames and return what the pad window was and drew on the last: its rect, its
    scroll range, the text on its draw list, and a readout's `Ctx` where one drew."""
    from hyperspace import ui_pad_views
    out: dict = {"texts": [], "rect": None, "ctx": None}
    real_body, real_dl = ui_pad._body, imgui.get_window_draw_list
    real_draw = ui_pad_views.draw

    def draw(*a, **k):
        out["room"] = a[3:7]
        out["ctx"] = real_draw(*a, **k)
        return out["ctx"]
    monkeypatch.setattr(ui_pad_views, "draw", draw)

    def body(p, table):
        out["texts"].clear()
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        with monkeypatch.context() as m:
            m.setattr(imgui, "get_window_draw_list", lambda: _Ink(real_dl(), out["texts"]))
            real_body(p, table)
        out["rect"] = (pos.x, pos.y, size.x, size.y)
        out["scroll"] = (imgui.get_scroll_max_x(), imgui.get_scroll_max_y())
    monkeypatch.setattr(ui_pad, "_body", body)
    for _ in range(n):
        frame(rig.panel)
    monkeypatch.setattr(ui_pad, "_body", real_body)
    monkeypatch.setattr(ui_pad_views, "draw", real_draw)
    return out


def node_window(shell, deck_rows, *, away=False, model=None):
    """The real pad window on a stand-in `NodeDesk` for the panel's table."""
    from hyperspace import ui_routing

    panel = shell.panel
    panel.desk = False
    panel.reg["ui.pad_diagram"].set(True)
    imgui.get_io().display_size = imgui.ImVec2(1400, 900)
    io = StandIn(model)
    panel.pad = io
    panel.devices = devices.DeviceRegistry(
        devices=[devices.PadDevice(ROLE, {}, devices.Context(reg=panel.reg), io=io)],
        ctx=devices.Context(reg=panel.reg))
    table = ui_routing.router_of(panel).table
    table.node_desk = SimpleNamespace(
        rows=lambda role=None: deck_rows if role == ROLE else [],
        serial=lambda role=None: len(deck_rows), under=lambda _b: False,
        holding=frozenset, away=lambda _b, _role=None: away, routed=list,
        held=list, key=tuple, pointable=lambda _n: False)
    return panel, table


def node_row(source, pid, words="Held"):
    return node_desk.Row(source, pid, "push", 1.0, words=words)
