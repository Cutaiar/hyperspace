"""The control window as its host opens it, the panel's process
(`panelmain`): its title, its size, and a request from outside that it come
to the front (`Front`), which the engine (`app.main`) takes too and passes on.

Two 4:3 panes side by side: the desk diagram on the left, the panel on the
right, the same size (`ui.panel_w` splits it). 900 tall is what every page
is laid out to fit; on a screen narrower than this the window opens as wide
as the screen (`placement.default_rect`) and `ui.panel_w` splits what there
is.

A leaf: imports nothing from the package."""

from __future__ import annotations

import contextlib
import signal
from typing import Any

TITLE = "Hyperspace"
CONTROL_SIZE = (2372, 900)
FRONT_SIGNAL = getattr(signal, "SIGURG", None)   # ignored by default: harmless to a build without the handler


class Front:
    """A request, from outside, that the app come to the front: `FRONT_SIGNAL`
    sent to the process (the Raycast command, on a press while the app is up).

    The app fronts itself because nothing else reliably can: macOS refuses an
    activation asked for by a background process, and scripting System Events
    needs an Automation permission per sender. `take` is read once a frame."""

    def __init__(self) -> None:
        self.asked = False
        self.before: Any = None
        self.installed = False

    def install(self) -> Front:
        if FRONT_SIGNAL is not None:
            try:
                self.before = signal.signal(FRONT_SIGNAL, self._heard)
                self.installed = True
            except (OSError, ValueError):   # not the main thread: no handler, no fronting
                pass
        return self

    def _heard(self, *_a) -> None:
        self.asked = True

    def take(self) -> bool:
        asked, self.asked = self.asked, False
        return asked

    def restore(self) -> None:
        sig = FRONT_SIGNAL
        if self.installed and sig is not None:
            self.installed = False
            with contextlib.suppress(Exception):
                signal.signal(sig, self.before)
