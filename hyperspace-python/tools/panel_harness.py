"""Drive a panel process from a script: ``panelmain``'s own window, pages and
wire, stepped from inside its frame.

    uv run python tools/panel_harness.py tools/drive_panel_pages.py --out /tmp/panel

It joins the engine already running (``hyperspace engine start``; ``--dir``
for another's folder), beside any panel the engine supervises. What the
script does lands on that engine as a person's would: a script that edits,
edits the show. ``--hidden`` opens the panel's window unshown.

A script is a file with ``script(d, panel, h)``, a generator that yields
once a frame: `d` is `ui_driver.Driver` (click, key, type by control id),
`panel` the panel, `h` the `Harness` (the pane's sections, node selection,
chords, pictures of the window, flicker). ``<out>/report.json`` holds what `h` noted, the loop's own frame
times and hitches, and the error if the script raised (exit 1).

Its input enters imgui's queue and the panel's key reader, past the window
server: it shows what the panel does with a click or a chord, not that macOS
delivers one. A file drop from another app and a native file dialog are the
system's, and are not driven here.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import traceback
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import glfw
import numpy as np
from imgui_bundle import imgui
from OpenGL import GL
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from ui_driver import Driver, _whole_in_view

from hyperspace import daemon, panelmain, ui_graph, ui_keys, ui_pane

MODS = {"cmd": glfw.KEY_LEFT_SUPER, "ctrl": glfw.KEY_LEFT_CONTROL, "shift": glfw.KEY_LEFT_SHIFT,
        "alt": glfw.KEY_LEFT_ALT}
KEYS = {"[": glfw.KEY_LEFT_BRACKET, "]": glfw.KEY_RIGHT_BRACKET, "esc": glfw.KEY_ESCAPE,
        "enter": glfw.KEY_ENTER, "space": glfw.KEY_SPACE, "tab": glfw.KEY_TAB}

QUIET_FRAMES = 15      # a view is open once this many frames asked nothing new
OPEN_LIMIT = 600       # …or after this many
BLOCK = 8              # px: the square a flicker is looked for in
SAMPLE = 2             # a watch keeps every SAMPLE-th pixel each way, so its frames fit in memory
SAME = 6.0             # mean channel difference (0–255) under which a block shows the same
RETURNS = 3            # a block that went back this often flickers


def key_code(name: str) -> int:
    """GLFW's code for `name`: a letter, a digit or a word of `KEYS`."""
    if name in KEYS:
        return KEYS[name]
    if len(name) == 1 and name.isalnum():
        return ord(name.upper())
    raise ValueError(f"no key {name!r}")


def flickering(frames: list[np.ndarray], block: int = BLOCK, same: float = SAME,
               returns: int = RETURNS) -> dict[str, Any]:
    """Which `block`-px squares of `frames` (H×W×3, one a frame) keep going
    back to what they showed before their last change, at any period: at least
    `returns` times. A picture that only moves on goes back rarely; one drawn
    and not drawn by turns does every other change. ``blocks`` how many, and
    ``box`` what holds them all (px, None: none)."""
    if not frames:
        return {"blocks": 0, "box": None}
    h, w = (n // block * block for n in frames[0].shape[:2])
    small = np.stack([f[:h, :w].reshape(h // block, block, w // block, block, -1).mean((1, 3))
                      for f in frames]).astype(np.float32)
    shown, before = small[0].copy(), small[0].copy()       # now, and before the last change
    changed_once = np.zeros(shown.shape[:2], bool)
    back = np.zeros(shown.shape[:2], int)
    for now in small[1:]:
        changed = np.abs(now - shown).mean(-1) > same
        back += changed & changed_once & (np.abs(now - before).mean(-1) <= same)
        before[changed] = shown[changed]
        shown[changed] = now[changed]
        changed_once |= changed
    ys, xs = np.nonzero(back >= returns)
    if not len(ys):
        return {"blocks": 0, "box": None}
    box = [int(xs.min()) * block, int(ys.min()) * block, int(xs.max() + 1) * block, int(ys.max() + 1) * block]
    return {"blocks": len(ys), "box": box}


class _Seeing(Driver):
    """`Driver`, noting which controls their window cuts off or hides: one is
    still drawn, and has a rect, where something else shows."""

    def __init__(self) -> None:
        super().__init__()
        self.cut: set[str] = set()

    def _wrap(self, real):
        noted = super()._wrap(real)

        def drawn(label, *a, **k):
            out = noted(label, *a, **k)
            whole = _whole_in_view(imgui.get_item_rect_min(), imgui.get_item_rect_max())
            key = label.split("##", 1)[1].lstrip("#") if "##" in label else label
            (self.cut.discard if whole else self.cut.add)(key)
            return out
        return drawn


class Harness:
    def __init__(self, host: panelmain.PanelHost, out: Path):
        self.host, self.out = host, out
        self.held: set[int] = set()                  # keys the script holds down
        self.notes: list[dict[str, Any]] = []
        self._shot: str | None = None
        self._look = False
        self.seen: np.ndarray | None = None          # the window as `look` last saw it
        self.scale = 1.0                             # …its pixels a window point
        self._watch: list[np.ndarray] | None = None
        self._over: list[str] = []                   # the controls a watch looks at; none: the window
        self.d: _Seeing | None = None
        self._last = time.perf_counter()
        self.frame_ms = 0.0                          # the last frame's wall time

    def note(self, **what: Any) -> None:
        self.notes.append(what)
        print("harness:", json.dumps(what), flush=True)

    # ---- actions: generators, one yield a frame ----

    def _opened(self, what: dict[str, Any], act: Any) -> Iterator[None]:
        """`act`, then frames until the panel asks nothing it has not been told;
        noted: its first reads, the longest frame and the time until then."""
        api = self.host.api
        assert api is not None          # a script runs only with a session
        misses = api.misses
        t0 = settled = time.perf_counter()
        act()
        longest, quiet, seen = 0.0, 0, misses
        for _ in range(OPEN_LIMIT):
            yield
            longest = max(longest, self.frame_ms)
            now = api.misses
            quiet = quiet + 1 if now == seen else 0
            if quiet == 0:
                settled = time.perf_counter()
            seen = now
            if quiet >= QUIET_FRAMES:
                break
        self.note(**what, first_reads=seen - misses, longest_ms=round(longest, 1),
                  settled_ms=round((settled - t0) * 1000.0, 1))

    def section(self, key: str) -> Iterator[None]:
        """Show section `key` (`ui_pane.KEYS`) in the side pane, timed (`_opened`)."""
        yield from self._opened({"section": key}, lambda: ui_pane.show(self.host.panel, key))

    def select(self, node: str) -> Iterator[None]:
        """Select GRAPH's node `node` (as ``render:channel.c``), whose view the
        side pane then shows, timed (`_opened`)."""
        yield from self._opened({"node": node}, lambda: ui_graph.select_node(self.host.panel, node))

    def chord(self, chord: str) -> Iterator[None]:
        """Hold ``"cmd+["`` for two frames, as the panel's key reader reads keys."""
        *mods, key = chord.lower().split("+")
        self.held = {MODS[m] for m in mods} | {key_code(key)}
        yield
        yield
        self.held = set()
        yield

    def shot(self, name: str) -> Iterator[None]:
        """The window as this frame draws it, to ``<out>/<name>.png``."""
        self._shot = name
        yield

    def look(self) -> Iterator[None]:
        """The window as this frame draws it, in `seen` (H×W×3), for `region`."""
        self._look = True
        yield

    def region(self, rect: tuple[float, float, float, float]) -> np.ndarray:
        """What `seen` shows inside `rect` (x0, y0, x1, y1 in window points)."""
        assert self.seen is not None
        x0, y0, x1, y1 = (max(0, int(v * self.scale)) for v in rect)
        return self.seen[y0:y1, x0:x1]

    def watch(self, name: str, frames: int = 180, over: list[str] | None = None) -> Iterator[None]:
        """Look at what of the controls `over` is in view (by id, as `Driver` finds
        them; None: the whole window) for `frames` and note what of them flickers
        (`flickering`); ``<name>.png`` is its last frame. A picture that loops,
        the live backdrop among them, goes back too: name the controls."""
        self._over, self._watch = list(over or ()), []
        for _ in range(frames):
            yield
        seen, self._watch = self._watch, None
        if seen:
            Image.fromarray(seen[-1]).save(self.out / f"{name}.png")
        self.note(watch=name, frames=len(seen), **flickering(seen, block=BLOCK // SAMPLE))
        self._last = time.perf_counter()             # the looking is no frame of the panel's

    # ---- the loop's hooks ----

    def tick(self) -> None:
        now = time.perf_counter()
        self.frame_ms, self._last = (now - self._last) * 1000.0, now

    def _crop(self, px: np.ndarray, window: Any) -> np.ndarray | None:
        """What holds every control `over` names, of the picture `px`."""
        if not self._over or self.d is None:
            return px
        rects = self.d.rects
        found = [rects[k] for k in self._over if k in rects and k not in self.d.cut]
        if not found:
            return None
        ww, _ = glfw.get_window_size(window)
        k = px.shape[1] / max(ww, 1)                 # framebuffer pixels a window point
        x0, y0 = (max(0, int(min(r[i] for r in found) * k)) for i in (0, 1))
        x1, y1 = (int(max(r[i] for r in found) * k) for i in (2, 3))
        return px[y0:y1, x0:x1]

    def grab(self, window: Any) -> None:
        """Before a swap: the back buffer, if a shot or a watch wants it."""
        if self._shot is None and self._watch is None and not self._look:
            return
        w, h = glfw.get_framebuffer_size(window)
        if w <= 0 or h <= 0:
            return
        GL.glReadBuffer(GL.GL_BACK)
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
        raw = GL.glReadPixels(0, 0, w, h, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
        px = np.frombuffer(cast(bytes, raw), dtype=np.uint8).reshape(h, w, 3)[::-1]
        if self._watch is not None:
            part = self._crop(px, window)
            if part is not None and (not self._watch or self._watch[0].shape == part[::SAMPLE, ::SAMPLE].shape):
                self._watch.append(part[::SAMPLE, ::SAMPLE].copy())
        if self._look:
            self.seen, self._look = px.copy(), False
            self.scale = w / max(glfw.get_window_size(window)[0], 1)
        if self._shot is not None:
            Image.fromarray(px).save(self.out / f"{self._shot}.png")
            self._shot = None


def hide_windows() -> None:
    """Every window made from now on is never shown and never takes the
    keyboard: what is drawn is read back as it is from a shown one."""
    create = glfw.create_window

    def hidden(*a: Any, **k: Any) -> Any:
        glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
        return create(*a, **k)

    glfw.create_window = hidden
    glfw.focus_window = lambda window: None


def run(script: Any, out: Path, folder: Path, *, laptop: bool = True, settle: int = 30) -> int:
    """`script` against the engine in `folder`, its output in `out`; 0 once it
    has run to its end."""
    out.mkdir(parents=True, exist_ok=True)
    d = _Seeing()
    d.record()
    st: dict[str, Any] = {"n": 0, "action": None, "done": False, "error": None, "reader": None}
    host = panelmain.PanelHost(folder)
    h = Harness(host, out)
    h.d = d

    def keys(window: Any, panel: Any) -> None:
        h.tick()
        if st["reader"] is None:
            def get_key(w: Any, k: int) -> int:
                return glfw.PRESS if k in h.held else glfw.get_key(w, k)
            st["reader"] = ui_keys.Reader(window, get_key=get_key)
        ui_keys.frame(panel, st["reader"], imgui.get_io())
        st["n"] += 1
        if st["done"] or st["n"] < settle or host.api is None:
            return
        try:
            if st["action"] is None:
                st["action"] = script(d, panel, h)
            next(st["action"])
            return
        except StopIteration:
            pass
        except Exception:  # noqa: BLE001 — the loop would carry on past it
            st["error"] = traceback.format_exc()
            print(st["error"], file=sys.stderr, flush=True)
        st["done"] = host.quitting = True

    host.keys = keys
    swap = glfw.swap_buffers

    def captured(window: Any) -> None:
        h.grab(window)
        swap(window)

    glfw.swap_buffers = captured
    try:
        panelmain.main(["--dir", str(folder), *(["--laptop"] if laptop else [])], host=host)
    finally:
        glfw.swap_buffers = swap
        if not st["done"] and st["error"] is None:
            st["error"] = "the panel closed before the script ended"
        (out / "report.json").write_text(json.dumps(
            {"notes": h.notes, "frames": host.times.report(), "error": st["error"]}, indent=1, default=str))
    return 0 if st["error"] is None else 1


def load(path: Path) -> Any:
    """`path`'s ``script``, what lies beside it importable."""
    sys.path.insert(0, str(path.resolve().parent))
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.script


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Drive a panel process from a script.")
    p.add_argument("script", type=Path, help="a file defining script(d, panel, h)")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--dir", type=Path, help="the engine's folder (default: this user's)")
    p.add_argument("--place", action="store_true",
                   help="open where this Mac's panel was left, and keep where it ends (default: "
                        "the primary screen, neither)")
    p.add_argument("--hidden", action="store_true",
                   help="show no window and take no focus")
    a = p.parse_args(argv)
    if a.hidden:
        hide_windows()
    return run(load(a.script), a.out, a.dir or daemon.folder(), laptop=not a.place)


if __name__ == "__main__":
    sys.exit(main())
