"""The panel's keys: the chords it claims before any key row reads them, and
its window's keys read and sent to the engine when it runs in a process of
its own.

**The chords** (`claim`), the same in both modes: ⌘V pastes the clipboard's
picture (`ui_media.paste`), ⌘[ / ⌘] go back and forward through the side
pane's views (`ui.PageHistory`), each claiming its key's edge first, so the
table's bare ``[`` and ``]`` (brightness) and a row on V never hear them; and
the files dropped on the panel window or handed it from an output window
go in (`ui_media.poll_intake`). In the app's own process the loop calls it
on `app.Keys`, every window's keys together; with no panel there it still
claims the chords, so ⌘[ in an output window is never brightness.

**In a panel process** (`Reader`, `frame`): once a panel frame, after
imgui's ``new_frame``, the window's keys are read by polling GLFW with
sticky keys on, so a key pressed and let go between two frames reads as
down once and is still a press; a press is an edge of what the window holds
down, made with the modifiers held then. The panel's chords are claimed on
them, then what is left goes to the engine as one ``keys`` message
(`surface.keys`, `PanelClient.keys`) with the panel's typing and menu flags
(``io.want_capture_keyboard``, `ui_kit.typing_in_menu`, the palette up), what
⌘Z goes by (`Panel.in_meta_section`) and, when they changed, the panel's own
key rows; then the panel's own rows hear the same presses (`ui_nav.keys`),
settled over the engine's rows (`PanelClient.key_chords`). A message is sent
when anything in it changed, and at least every `surface.keys.RESEND_S`
while a key is down, so the engine never holds a key a silent panel let go;
its rows when they change, after a refusal and at least every
`surface.keys.CHORDS_S` it sends, so a new session hears them. A key counts for the panel's own rows by the same rule as for the engine's
(`surface.keys.free`)."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable
from typing import Any

import glfw

from . import ui_client, ui_command, ui_kit, ui_media, ui_nav
from .surface import keys as wire_keys
from .ui import go_view, view_of

# every key code GLFW names, polled each panel frame
CODES = tuple(sorted({v for k, v in vars(glfw).items()
                      if k.startswith("KEY_") and isinstance(v, int)
                      and wire_keys.KEY_LO <= v <= wire_keys.KEY_HI}))


def claim(panel: Any, keys: Any) -> None:
    """The panel's chords for one frame, each claiming its key's edge on
    `keys` (`app.Keys`, a `Reader`) before any key row reads it (see the
    module). `panel` None: the chords are claimed and do nothing."""
    sup = keys.super()
    if sup and keys.pressed(glfw.KEY_V) and panel is not None:
        ui_media.paste(panel)
    if panel is not None:
        ui_media.poll_intake(panel)
    hist = getattr(panel, "history", None)      # (a panel from before a hot reload)
    if hist is not None:
        hist.note(view_of(panel))               # however the view changed since
    if sup:
        for key, by in ((glfw.KEY_LEFT_BRACKET, -1), (glfw.KEY_RIGHT_BRACKET, 1)):
            if keys.pressed(key) and hist is not None and (view := hist.step(by)) is not None:
                go_view(panel, view)


class Reader:
    """The panel window's keys, read once a panel frame (see the module).
    `get_key(window, key)` reads one key (GLFW's); `seconds` the clock a
    resend is timed by."""

    def __init__(self, window: Any, *, get_key: Callable[[Any, int], int] | None = None,
                 seconds: Callable[[], float] = time.monotonic):
        self.window = window
        self.get_key = get_key if get_key is not None else glfw.get_key
        self.seconds = seconds
        if get_key is None:
            glfw.set_input_mode(window, glfw.STICKY_KEYS, glfw.TRUE)
        self.down: frozenset[int] = frozenset()
        self.new: list[tuple[int, int]] = []        # (key, mods) pressed this frame
        self.edges: set[int] = set()                # …of those, the ones that count, unclaimed
        self.claimed: set[int] = set()
        self.typing = self.menu = False
        self.last: dict[str, Any] | None = None     # the last message sent, but its presses and chords
        self.chords: list | None = None             # the chords it last sent
        self.chords_at = float("-inf")
        self.sent_at = float("-inf")

    def poll(self, typing: bool, menu: bool) -> None:
        """The window's keys now, with the panel's flags this frame."""
        down = frozenset(k for k in CODES if self.get_key(self.window, k) == glfw.PRESS)
        mods = wire_keys.mods_of(down)
        self.new = [(k, mods) for k in sorted(down - self.down)]
        self.down, self.typing, self.menu = down, typing, menu
        self.edges = {k for k, _ in self.new if wire_keys.free(k, typing, menu)}
        self.claimed = set()

    # ---- what `claim` and the panel's own rows ask, as `app.Keys` answers ----

    def pressed(self, key: int) -> bool:
        """`key` pressed this frame, and counting; asked once (a claim takes it)."""
        if key in self.edges:
            self.edges.discard(key)
            self.claimed.add(key)
            return True
        return False

    def _mod(self, bit: int) -> bool:
        keys = [k for k in self.down if wire_keys.free(k, self.typing, self.menu)]
        return bool(wire_keys.mods_of(keys) & bit) or any(m & bit for k, m in self.new
                                                          if k in self.edges or k in self.claimed)

    def shift(self) -> bool:
        return self._mod(wire_keys.MOD_SHIFT)

    def super(self) -> bool:
        return self._mod(wire_keys.MOD_SUPER)

    def control(self) -> bool:
        return self._mod(wire_keys.MOD_CONTROL)

    # ---- the message ----

    def message(self, panel: Any) -> dict[str, Any] | None:
        """This frame's ``keys`` message, the chords `claim` took left out;
        None when there is nothing new to say (see the module)."""
        where = panel.in_meta_section() if hasattr(panel, "in_meta_section") else False
        doc: dict[str, Any] = {
            "down": sorted(self.down)[:wire_keys.MAX_DOWN],
            "pressed": [[k, m] for k, m in self.new if k not in self.claimed][:wire_keys.MAX_PRESSED],
            "typing": self.typing, "menu": self.menu,
            "where": where if where is None or isinstance(where, (bool, str)) else bool(where)}
        chords = [[n, sorted(m)] for n, m in ui_nav.key_chords(panel)]
        now = self.seconds()
        state = {**doc, "pressed": []}
        quiet = not doc["pressed"] and state == self.last and chords == self.chords
        if quiet and (not self.down or now - self.sent_at < wire_keys.RESEND_S):
            return None
        self.last, self.sent_at = state, now
        if chords != self.chords or now - self.chords_at >= wire_keys.CHORDS_S:
            self.chords, self.chords_at = chords, now
            return {**doc, "chords": chords}
        return doc


def frame(panel: Any, reader: Reader, io: Any) -> None:  # DEBT: output-window-keys-miss-panel-rows
    """Once a panel frame in a panel process, after imgui's ``new_frame``
    (`io` its io, whose ``want_capture_keyboard`` holds this frame's value
    only then): the window's keys read, the panel's chords claimed, the rest
    sent to the engine, then the panel's own key rows; the palette's chord
    gives the window the keyboard."""
    menu = bool(ui_kit.typing_in_menu(panel) or ui_command.is_open(panel))
    reader.poll(bool(io.want_capture_keyboard) or menu, menu)
    claim(panel, reader)
    client = ui_client.of(panel)
    doc = reader.message(panel)
    if client is not None and doc is not None and client.keys(doc) is not None:
        reader.chords = None                    # refused: the rows are said again next time
    ui_nav.keys(panel, reader, beside=client.key_chords() if client is not None else ())
    if ui_command.asked(panel):
        with contextlib.suppress(Exception):    # a window that cannot take focus keeps going
            glfw.focus_window(reader.window)
