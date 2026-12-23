"""Real input through macOS (`Quartz.CGEventPost`), sent only where it cannot
reach anything this run did not start.

Every event is checked first (`Guard`): the frontmost app is one of the
processes named (the run's own, or a child of one), and a mouse event's point
lies on a window of one of them with no other's window over it. A check that
fails raises `FocusMoved` before anything is sent, every key and button held
is let go, and nothing more is sent. Needs Accessibility (to post events) and
Screen Recording (to see windows and take pictures); `preflight` says which is
missing and asks for neither."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator
from typing import Any

# macOS virtual key codes of what the scripts press
KEYCODES = {"a": 0, "s": 1, "g": 5, "z": 6, "v": 9, "k": 40, "p": 35, "[": 33, "]": 30, "enter": 36,
            "esc": 53, "/": 44}
MODIFIERS = {"cmd": (55, 1 << 20), "shift": (56, 1 << 17), "ctrl": (59, 1 << 18), "alt": (58, 1 << 19)}


class FocusMoved(RuntimeError):
    """Input would have reached something this run did not start."""


def preflight() -> str:
    """"" when this process may drive the Mac, else why not, in words."""
    if sys.platform != "darwin":
        return "the input scripts run on macOS only"
    try:
        import Quartz
    except ImportError as e:
        return f"pyobjc's Quartz is not installed ({e})"
    missing = []
    if not Quartz.CGPreflightPostEventAccess():
        missing.append("Accessibility")
    if not Quartz.CGPreflightScreenCaptureAccess():
        missing.append("Screen Recording")
    if missing:
        return (f"{' and '.join(missing)} permission is missing for this terminal: grant it in "
                "System Settings ▸ Privacy & Security, restart the terminal and run again")
    return ""


def family(roots: Iterable[int], table: str) -> set[int]:
    """`roots` and all their descendants, of a ``ps -axo pid=,ppid=`` `table`."""
    pairs = [tuple(map(int, line.split())) for line in table.split("\n") if line.strip()]
    got = set(roots)
    while True:
        more = {pid for pid, parent in pairs if parent in got} - got
        if not more:
            return got
        got |= more


def covering(windows: list[dict[str, Any]], point: tuple[float, float]) -> int | None:
    """The pid of the front-most ordinary window over `point`; `windows` front
    to back, each ``{pid, layer, rect: (x, y, w, h)}``."""
    px, py = point
    for w in windows:
        x, y, ww, hh = w["rect"]
        if w["layer"] == 0 and x <= px < x + ww and y <= py < y + hh:
            return w["pid"]
    return None


class Guard:
    """What may be sent: `roots` are the pids this run started. `frontmost` and
    `windows` read the Mac (`Mac`); a test hands its own."""

    def __init__(self, roots: Iterable[int], frontmost: Callable[[], int | None],
                 windows: Callable[[], list[dict[str, Any]]], table: Callable[[], str]):
        self.roots = set(roots)
        self.frontmost, self.windows, self.table = frontmost, windows, table

    def ours(self) -> set[int]:
        return family(self.roots, self.table())

    def check(self, at: tuple[float, float] | None = None) -> None:
        ours = self.ours()
        front = self.frontmost()
        if front not in ours:
            raise FocusMoved(f"the frontmost app (pid {front}) is not one this run started")
        if at is not None and (over := covering(self.windows(), at)) not in ours:
            raise FocusMoved(f"the window at {at} is pid {over}'s, not one this run started")


class Mac:
    """The Mac as `Guard` reads it."""

    @staticmethod
    def frontmost() -> int | None:
        from AppKit import NSWorkspace
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        return None if app is None else int(app.processIdentifier())

    @staticmethod
    def windows() -> list[dict[str, Any]]:
        import Quartz
        got = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID) or []
        out = []
        for w in got:
            b = w[Quartz.kCGWindowBounds]
            out.append({"pid": int(w[Quartz.kCGWindowOwnerPID]), "layer": int(w[Quartz.kCGWindowLayer]),
                        "id": int(w[Quartz.kCGWindowNumber]),
                        "rect": (b["X"], b["Y"], b["Width"], b["Height"])})
        return out

    @staticmethod
    def table() -> str:
        return subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, check=True).stdout


def activate(pid: int) -> None:
    """Bring `pid`'s app forward, one this run started."""
    from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if app is not None and app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps):
        return
    script = f'tell application "System Events" to set frontmost of (first process whose unix id is {int(pid)}) to true'
    subprocess.run(["osascript", "-e", script], check=False, capture_output=True)


class Input:
    """Events through `guard`, as generators where a person's hand takes time
    (one yield a frame of the panel under test)."""

    def __init__(self, guard: Guard):
        import Quartz
        self.q, self.guard = Quartz, guard
        self.held: list[int] = []

    def _key(self, code: int, down: bool, flags: int) -> None:
        e = self.q.CGEventCreateKeyboardEvent(None, code, down)
        self.q.CGEventSetFlags(e, flags)
        self.q.CGEventPost(self.q.kCGHIDEventTap, e)

    def chord(self, chord: str) -> Iterator[None]:
        """``"shift+cmd+z"`` pressed and let go, checked before every event."""
        *mods, key = chord.split("+")
        flags = 0
        try:
            for m in mods:
                code, bit = MODIFIERS[m]
                flags |= bit
                self.guard.check()
                self._key(code, True, flags)
                self.held.append(code)
                yield
            self.guard.check()
            self._key(KEYCODES[key], True, flags)
            self.held.append(KEYCODES[key])
            yield
            yield
        finally:
            self.release()
        yield

    def text(self, words: str) -> Iterator[None]:
        for ch in words:
            self.guard.check()
            for down in (True, False):
                e = self.q.CGEventCreateKeyboardEvent(None, 0, down)
                self.q.CGEventKeyboardSetUnicodeString(e, len(ch), ch)
                self.q.CGEventPost(self.q.kCGHIDEventTap, e)
            yield

    def release(self) -> None:
        """Every key held let go: always safe, a release reaches no one new."""
        while self.held:
            self._key(self.held.pop(), False, 0)

    def mouse(self, kind: str, at: tuple[float, float], button_down: bool = False) -> None:
        """One left-button event (``moved``, ``down``, ``dragged``, ``up``) at
        screen point `at`. ``up`` is sent unchecked, to let go of what is held."""
        kinds = {"moved": self.q.kCGEventMouseMoved, "down": self.q.kCGEventLeftMouseDown,
                 "dragged": self.q.kCGEventLeftMouseDragged, "up": self.q.kCGEventLeftMouseUp}
        if kind != "up":
            self.guard.check(at)
        e = self.q.CGEventCreateMouseEvent(None, kinds[kind], at, self.q.kCGMouseButtonLeft)
        self.q.CGEventPost(self.q.kCGHIDEventTap, e)

    def click(self, at: tuple[float, float]) -> Iterator[None]:
        self.mouse("moved", at)
        yield
        yield
        self.mouse("down", at)
        try:
            yield
            yield
        finally:
            self.mouse("up", at)
        yield

    def drag(self, a: tuple[float, float], b: tuple[float, float], frames: int = 30) -> Iterator[None]:
        self.mouse("moved", a)
        yield
        self.mouse("down", a)
        at = a
        try:
            yield
            for i in range(1, frames + 1):
                at = (a[0] + (b[0] - a[0]) * i / frames, a[1] + (b[1] - a[1]) * i / frames)
                self.mouse("dragged", at)
                yield
            yield
            self.guard.check(b)
        finally:
            self.mouse("up", at)
        yield


def picture(window_id: int, path: str) -> None:
    """One window, and nothing else of the screen, to `path`."""
    subprocess.run(["screencapture", "-x", "-o", "-l", str(window_id), path], check=False, capture_output=True)
