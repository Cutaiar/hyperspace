"""Hyperspace entry point — GLFW windows in one GL share group.

The *render* window is pure moderngl output, the thing on the projector or
TV: no imgui in it, ever. With ``screens`` in the store's ``output`` namespace
there is one render window per listed output. A hidden *root*
window holds the context the frame is rendered on, which no unplugged display can
take; every output's window shows the frame through an
`outputs.Presenter` in its own context (`_draw_render`), and the first live one's
swap paces the loop (`pacing.py`). This process draws no panel: the control
window, with every widget, is a process of its own (`panelmain.py`), a client
over the control API that the engine starts and supervises (`panelwatch.py`).
Keys are polled, not callback-driven: the render windows' by the engine
(`Keys`), a panel window's by its panel, which says them to the engine
(`ui_keys`); the mouse orbits, pans and zooms in the render window only.
overlay.py owns where the render window goes (screen, fullscreen, overlay)
through the output.* params. ``hyperspace --laptop`` (or ``--single``)
launches for one screen with no projector (config.laptop).

  ← / →  shape      space  pause      P  points     R  reset view
  [ / ]  brightness , / .  speed      H  panel
  M  mic on/off     K  play/pause
  1–9, 0  panel sections              - / =  previous / next section
  Cmd+R  restart the whole process (same terminal, cold reload)
  ↑ / ↓  4D perspective — holding accelerates toward the range limit
  drag  turn        ⇧drag / right-drag  pan   scroll  zoom about cursor
  L  lines          F  faces
  T  overlay: float the render over the screen    G  clicks through it
     (only with the output namespace's overlay on)
  F1–F8  load a loadable patch of the bank               ⇧F1–F8  save the live state as it
  B  tap tempo      ⇧B  LFO trigger: the downbeat is now, synced LFOs restart
  Cmd+Z / Ctrl+Z  undo the last gesture or load here  with ⇧  redo (undo.py)

Every input path — keys, the Xbox-layout gamepad, a MIDI controller, the
analyzer's lanes — is one binding table over the parameter registry
(params.py, routing.py): a row names a source, a param id and an
operation, nothing touches state directly. The table is meta.desk
(factory default in routing.py; MIDI rows editable from the panel by
right-click → Learn). The mouse, the sticks and ↑/↓ are the one thing
outside the table — relative writers — and they nudge a param's *base*
(Param.nudge / scale), so a performer's offset rides on the move rather
than folding into it.

The panel's cheat sheet (ui.CHEATSHEET) is the canonical human list.

The engine hot-reloads (hotreload.py): save a module on its watch list
(hotreload.MODULES) while the app runs and live objects pick the code up
in place; modules not listed need a restart; a broken
save keeps the last good version and shows the error on a panel's banner and
SYSTEM page. This file is the one cold piece — its loop is on the stack — so
keep it thin: put anything you'll want to iterate on live in the modules
it calls.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, NamedTuple

# pyGLFW and imgui_bundle each ship a libglfw; loading both trips ObjC class
# collisions on macOS. Point pyGLFW at imgui_bundle's copy before it loads.
if "PYGLFW_LIBRARY" not in os.environ:
    _spec = importlib.util.find_spec("imgui_bundle")
    if _spec and _spec.origin:
        _dylib = Path(_spec.origin).parent / "libglfw.3.dylib"
        if _dylib.exists():
            os.environ["PYGLFW_LIBRARY"] = str(_dylib)

import glfw
import moderngl
import numpy as np
import setproctitle

from . import (
    LAUNCHED,
    config,
    daemon,
    detected,
    devices,
    devicesettings,
    filewatch,
    fractal,
    gamepad,
    glfwreads,
    gpu,
    grip,
    lfo,
    macapp,
    navtable,
    node_desk,
    panelwatch,
    placement,
    playlist,
    poi,
    sandbox,
    shapeframe,
    sources,
    sourcewatch,
    surfaces,
    tempo,
    totem,
)
from . import ghost as ghosts
from . import graph as rgraph
from . import surface as control_api
from . import undo as undos
from . import world as worlds
from .audio import AudioEngine
from .bands import CEIL
from .computers import Computers
from .control import Control
from .controlwindow import CONTROL_SIZE, TITLE, Front
from .deck import KEYS, MOUSE, Deck, DeckHooksMade, Fade, MetaController, Mix, register_xfade
from .deck import dreams as deck_dreams
from .displays import DisplayList, Running, Wanted, opened_of, wanted
from .frametimes import FrameTimes
from .geometry import camera_px_per_unit
from .hands import room as hands_room
from .hotplug import Hotplug
from .hotreload import HotReloader
from .learn import Learn
from .library import LAUNCH_SCREEN, NO_LIBRARY, Library
from .library import home as library_home
from .media import live as media_live
from .media import pool as media_pool
from .media import proxy as media_proxy
from .media import publish, record
from .media import remote as remote_pictures
from .media import shared as shared_pictures
from .media.channels import Channels, MediaState
from .media.folder import MediaFolder
from .media.panel import GRAPH as PANEL_GRAPH
from .media.panel import PanelSource
from .media.record import MADE_IN, Recorder, record_folder
from .midiports import port_names
from .outputs import (
    FRAME_SAMPLES,
    MAX_OUTPUTS,
    Also,
    CanvasState,
    Handoff,
    Offscreen,
    OutputDraw,
    Presenter,
    Preview,
    Root,
    Slot,
    Snapshot,
    Switches,
    fit,
    register_canvas,
)
from .overlay import RENDER_DEFAULT, GlfwBackend, Output, register_switches, render_index
from .pacing import Pacer
from .params import Registry, build_meta
from .patchthumb import PatchThumbs
from .players import Players
from .pointer import Pointer, Through
from .render import Renderer
from .routing import SLEW_DEFAULT_S, Bindings, Router, bindings_path, register_desk
from .soundin import Inputs
from .surface import actions as action_log
from .surface import keys as panel_keys
from .surface.controller import Bare, Hand, On
from .surfacelist import Kept, SurfaceList
from .surfaces import Surface
from .view import DEFAULT_CAMERA, SHAPE, SHAPE_KIND, CameraState, ViewState, shape_of
from .watchdog import LOG_NAME, RenderWatch, Watchdog

# the library's name when the config didn't read and nothing says where it is: never a
# folder, so nothing is listed and every save is refused in words (`Library.missing`)
CONFIG_UNREAD = "(the config did not read)"
RENDER_SIZE = (1280, 820)
ROOT_SIZE = (64, 64)     # the hidden window that holds the render context: never drawn on

# 4D perspective hold keys move depth4 in the taper's own log space —
# octaves of (depth − 1) — so travel feels even across the whole throw.
# The rate eases in quadratically from a tap-sized nudge to full speed.
D4_RATE0 = 0.45   # octaves/s at the instant of the press
D4_RATE1 = 3.6    # octaves/s once the ramp completes
D4_RAMP = 1.8     # seconds of hold to reach full rate

# the key / pad / MIDI / lane binding tables live in routing.py (meta.desk);
# these are the keys the loop still handles itself (the cheat-sheet test reads
# it). R and F1–F8 / ⇧F1–F8 are table rows (routing.LOOP_KEY_ROWS).
LOOP_KEYS = ("SUPER+R", "SUPER+LEFT_BRACKET", "SUPER+RIGHT_BRACKET",
             "UP", "DOWN")


def _err(where: str, e: Exception) -> str:
    return f"{where}: {type(e).__name__}: {e}"[:160]


# ---- Ctrl-C ----

QUIT_GRACE_S = 2.0      # a second Ctrl-C this long after the first: out now, teardown or no
QUIT_HARD_S = 5         # and out anyway this long after the first, loop or no loop (whole seconds)


@dataclass
class Quit:
    """What a Ctrl-C asked for: `at` is when the first signal arrived."""

    at: float | None = None
    handler: Any = None             # what we installed, so a restore knows ours from another's
    before: dict = field(default_factory=dict)      # signal → what was handling it before us
    armed: bool = False             # the SIGALRM backstop is set

    @property
    def asked(self) -> bool:
        return self.at is not None


def _exit_now() -> None:
    """The escape hatch: no teardown, no traceback, 130 — a shell's own code
    for a Ctrl-C."""
    print("quit: forced", file=sys.stderr, flush=True)
    os._exit(130)       # every exit hook skipped: that is the point


def _arm_hard_exit(quitting: Quit) -> None:
    """A deadline on the quit once it has been heard: `QUIT_HARD_S` from the
    signal, the kernel ends the process.

    For the quit the loop never gets to — the frame wedges after the signal
    was taken, or the teardown itself does. SIGALRM left at SIG_DFL, so the
    alarm is the kernel's and so is the kill: no handler, no thread and no
    GIL are needed once it is set.

    What it cannot do is cover a main thread that was *already* wedged in a
    native call when the signal arrived. CPython runs a Python handler only
    where the interpreter reaches a check point, so nothing here runs, and
    there is nothing to arm (measured on a `pthread_mutex_lock`
    deadlock). That is true of every Python handler, SIGINT's own default
    included — it is why SIGTERM is left to the kernel entirely.

    Disarmed by `_restore_quit_signals` the moment `main` is through its
    teardown, so a show that quits normally never meets it.
    """
    sig = getattr(signal, "SIGALRM", None)
    if sig is None or quitting.armed:       # no SIGALRM on Windows; arm once
        return
    try:
        # one timer for the whole process, and `alarm` would silently take it:
        # a caller of `main` with a deadline of its own keeps it, and this quit
        # goes without a backstop rather than cancel someone else's. Read with
        # getitimer, which an alarm also sets, so there is no window where
        # theirs is ours (`signal.alarm` can only read its answer by replacing it)
        if signal.getitimer(signal.ITIMER_REAL)[0]:
            return
        quitting.before.setdefault(sig, signal.getsignal(sig))
        signal.signal(sig, signal.SIG_DFL)  # the default action is "terminate": no Python needed
        signal.alarm(QUIT_HARD_S)
    except (OSError, ValueError, AttributeError):
        return
    quitting.armed = True


def _install_quit_signals(quitting: Quit | None = None, *, clock=time.perf_counter,
                          hard=_exit_now) -> Quit:
    """Ctrl-C asks the loop to quit; it never unwinds the stack.

    With no handler of ours, SIGINT raises KeyboardInterrupt wherever the
    signal lands — mid-frame, inside a draw — and `main` dies with a
    traceback, every window, the audio stream and the devices still open and
    the window placement unsaved. A handler instead sets `Quit.at`, and the
    loop leaves by the door a window close uses, so the one teardown runs
    (`close_all`).

    The first signal also arms `_arm_hard_exit`, a deadline for the quit the
    loop never gets to, and a further signal `QUIT_GRACE_S` after the first
    is the same exit for someone who would rather not wait; one inside that
    window is a double tap, and is ignored.

    **SIGINT only.** Handling SIGTERM too is a trap: a Python handler runs only where the interpreter
    reaches a check point, so a main thread wedged in a driver call cannot
    take the signal at all, and a launcher's one SIGTERM — which the kernel's
    default disposition would have made fatal — would leave a hung show
    running (measured). Nothing in this process can act while that thread is
    stuck, so there is nothing to trade for it. SIGINT is
    different only because CPython installs a Python handler for it at
    startup whatever we do, so there is no kernel guarantee there to lose.

    Call it again with the same `Quit` to re-register the handler, in case
    something opened in between installed its own; `_restore_quit_signals`
    puts back what was there before.
    """
    quitting = Quit() if quitting is None else quitting

    def handler(signum, frame) -> None:      # the signal module's shape
        now = clock()
        if quitting.at is None:
            quitting.at = now
            _arm_hard_exit(quitting)
        elif now - quitting.at >= QUIT_GRACE_S:
            hard()

    quitting.handler = handler
    try:
        before = signal.signal(signal.SIGINT, handler)
    except (OSError, ValueError):      # not the main thread; the loop is, so not the app
        return quitting
    if before is not handler:          # the second install: keep the first call's answer
        quitting.before.setdefault(signal.SIGINT, before)
    return quitting




def _restore_quit_signals(quitting: Quit) -> None:
    """Disarm the hard exit and put back whatever was handling SIGINT (and
    SIGALRM) before `main` — a tool that runs `main` in its own process
    (`tools/driven_engine.py`) goes on working after it, and a Ctrl-C of its
    is its own. A handler
    that is no longer ours was installed by someone who meant it, and is left
    alone.
    """
    sig = getattr(signal, "SIGALRM", None)
    if sig is not None and quitting.armed:
        _quiet(lambda: signal.alarm(0))
        quitting.armed = False
    for s, before in quitting.before.items():
        if s is not sig and signal.getsignal(s) is not quitting.handler:
            continue
        try:
            signal.signal(s, before)
        except (OSError, ValueError):
            pass
    quitting.before.clear()


def _quiet(fn) -> None:
    try:
        fn()
    except Exception:  # noqa: BLE001, S110 — teardown is best-effort
        pass


def _close_each(closes) -> None:
    """Every one of `closes` called, whichever raises: one output's or deck's
    teardown never leaves another's open (deck 2's segment workers
    would outlive a raise in deck 1's close otherwise)."""
    for close in closes:
        _quiet(close)


@dataclass
class _Closer:
    """Something `close_all` closes that is a function, not an object."""

    fn: Callable[[], None]

    def close(self) -> None:
        self.fn()


def close_all(audio, *adapters) -> None:
    """Every optional adapter's `close()` — the device registry (every
    device, the pad included), the dream worker — then the
    audio stream, best-effort, so a broken port never blocks a quit or a
    restart. The one list for both exits; `None` for an
    adapter that was never opened. The closes share one deadline, `media.pool.EXIT_S` from here — each waits
    what is left of it at most."""
    _quiet(media_pool.begin_exit)
    try:
        for a in adapters:               # a process takes its time to go: they are told all at once
            if isinstance(a, (panelwatch.Watch, sourcewatch.Watches)):
                _quiet(a.going)
        for a in adapters:
            if a is not None:
                _quiet(a.close)
        _quiet(audio.stop)
    finally:
        _quiet(media_pool.end_exit)     # the deadline is the exit's alone


class MediaResolver:
    """The app's `media.adapters.Resolver`: the file kinds from
    the media folder's last scan, live feeds from the device registry's
    `media_feeds` (the ndi / syphon / camera entries' last
    scans — `devices` is pointed at the registry once it exists). Both are
    lookups in what a scan already made, never a scan: the MEDIA page asks
    every frame. `stamp` is what tells a replaced file: the scan's size
    and mtime for the id, and its status, so a file that finishes
    downloading opens afresh; `status` is the scan's
    word on a file (`fetching` is never opened)."""

    def __init__(self, folder: MediaFolder, devices=None, builtin: dict | None = None):
        self.folder = folder
        self.devices = devices
        # the app's own pictures: `panel:graph` → its `PanelSource`,
        # the one object every call, so `channels._stale` keeps it
        self.builtin: dict = dict(builtin or {})

    @property
    def proxy_cache(self) -> Path:
        return self.folder.proxy_cache

    def path(self, sid: str) -> Path | None:
        return self.folder.path(sid)

    def live(self, sid: str):
        own = getattr(self, "builtin", {}).get(sid)
        if own is not None:
            return own
        reg = getattr(self, "devices", None)
        return None if reg is None else reg.media_feeds().get(sid)

    def stamp(self, sid: str):
        e = self.folder.entry(sid)
        return None if e is None else (e.size, e.mtime, e.status)

    def status(self, sid: str) -> str:
        return self.folder.status(sid)

    def prefer_shared(self, sid: str) -> str:
        return self.folder.prefer_shared(sid)


class MediaIO:
    """The media side of the app: the folder (scanned on its own
    timer), the deck's channels, polled once a frame in the scene-setter
    slot, and the close that both exits run — every source closed on the
    channels' closer thread within a 1.5 s budget
    (`channels.CLOSE_BUDGET_S`), the folder's timer stopped, the proxy
    worker and the pool told to stop without waiting, all inside the
    exit's one deadline (`media.pool.left`), so the exit stays
    under 2 s. The workers are daemon threads, so one stuck in a read
    never holds the interpreter's exit."""

    def __init__(self, folder: MediaFolder, state: MediaState):
        self.folder, self.state = folder, state
        self.off_air: list = []       # the channels of the decks but the first
        self.heard: Callable[[], Any] | None = None   # the channels on air; None: `state`

    def seat(self, meta) -> None:
        """The meta controller's two `Deck`s: `state` is the first's channels and the other's
        are polled beside it, and the mixer plays whichever `Deck` is on air, as it moves."""
        self.off_air[:] = [c for c in (d.loaded_patch.media for d in meta.decks)
                           if c is not self.state]
        self.heard = lambda: meta.on_air.loaded_patch.media

    def poll(self, dt: float, now: float) -> None:
        # each source read once a frame from here on, whichever deck asks
        # (both renderers are handed the same `MediaFrame`)
        self.state.sources.begin_frame()
        heard = self.heard() if self.heard is not None else self.state
        # the deck not heard first, so what it lets go is let go before the one on air asks
        for channels in sorted((self.state, *self.off_air), key=lambda c: c is heard):
            channels.poll(dt, now, heard=channels is heard)   # the mixer plays the deck on air

    def close(self) -> None:
        for channels in self.off_air:
            _quiet(channels.drop_sources)
        _quiet(self.state.close)
        _quiet(self.folder.stop)
        _quiet(media_proxy.cancel_all)
        _quiet(lambda: media_pool.shutdown(wait=False))


def _open_media(lib_path: str, home: Path) -> MediaIO:
    """The media folder — `<library>/media/` shared when ``library.path``
    is set, `<home>/media/` this Mac's own, the proxies and thumbnails in
    `<home>/media-cache/` — and the channels over it. The folder's scans
    start now, on the pool."""
    folder = MediaFolder(Path(lib_path) / "media" if lib_path else None,
                         home / "media", home / "media-cache")
    folder.start()
    return MediaIO(folder, MediaState(MediaResolver(folder)))


def _destroy_windows(windows) -> None:
    """Destroy every window one by one, before `glfw.terminate()` — never
    terminate with a window still open (the exit crash, macOS's "Python
    closed unexpectedly"). pyGLFW's `terminate()` frees every window's
    Python callbacks (their ctypes closures) *before* `glfwTerminate`
    destroys the windows, and on macOS destroying a window pumps the
    event queue: a key, click, mouse move or scroll still queued for a
    window not yet destroyed (the quit key, the hand on the mouse) then
    calls a freed closure — SIGSEGV in `ffi_closure_SYSV_inner`.
    `destroy_window` clears that window's callbacks in C before it pumps
    and frees its closures only after, so the windows go one at a time
    safely and `terminate` finds none left. `None` (a window never
    opened) is skipped; each is best-effort, so one bad handle stops none."""
    for w in windows:
        if w:
            _quiet(lambda w=w: glfw.destroy_window(w))


def _restart(audio, adapters, save=None, windows=()) -> None:
    # execv swaps the process image in place — same PID, same terminal,
    # same stdio — so stdout doesn't detach and the user's shell keeps
    # owning the child. The OS reclaims the GL contexts and audio device
    # on image swap; we still close the ports and stop the audio stream
    # first so Core Audio doesn't complain about a stream vanishing
    # mid-callback and the next image finds the MIDI ports free.
    # `save` remembers where the windows are (_save_windows), so the next
    # image opens them there.
    if save is not None:
        _quiet(save)
    close_all(audio, *adapters)
    _destroy_windows(windows)        # every window before terminate: the exit crash
    _quiet(glfw.terminate)
    _quiet(media_live.end_warms)     # a child still warming a library would outlive the image
    os.execv(sys.executable, _command_line())


def _command_line() -> list[str]:
    """This process's command line, to run again: the interpreter and `sys.argv`,
    or, for a ``python -c`` launch (whose `sys.argv` keeps no code to run), the
    command line the interpreter was given (`sys.orig_argv`)."""
    if sys.argv[:1] == ["-c"] and getattr(sys, "orig_argv", None):
        return [sys.executable, *sys.orig_argv[1:]]
    return [sys.executable, *sys.argv]


def _save_windows(home, render_win, ctrl_win, output, more=(), slots=(), away=None) -> None:
    """Remember where the windows are, in this Mac's store
    (placement.py) — on quit and on restart only. Always the *windowed*
    rect: a fullscreen or overlay render window is remembered by the rect
    `Output` would restore, and a minimised window keeps its old entry.
    `more`: the later render outputs' `Output`s in the config's order,
    None for one not opened this run — its old entry is
    kept, as a minimised window's is. `slots`: every window's spot again, by
    the display it's on (`placement.spot`). `render_win` None: output 1 has
    no display this run. `away`: where windows closed or held were (`Hotplug.away_spots`).
    `ctrl_win` None: no control window here, and its kept place stays."""
    def minimised(win) -> bool:
        return bool(glfw.get_window_attrib(win, glfw.ICONIFIED))

    control = None
    if ctrl_win is not None and not minimised(ctrl_win):
        control = (*glfw.get_window_pos(ctrl_win), *glfw.get_window_size(ctrl_win))
    def rect_of(o) -> tuple | None:
        return None if o is None or o.win is None or minimised(o.win) else o.windowed_rect()

    render = [rect_of(output) if render_win is not None else None, *(rect_of(o) for o in more)]
    spots = {sl.display: rect_of(sl.output) for sl in slots if sl.opened and sl.display}
    spots.update({a.display: rect_of(a.output) for sl in slots for a in sl.also})
    placement.save(home, control, render, placement.screens(glfw), spots, away)


def _slots(cfg: dict | None, scr: list | None = None, notes: list | None = None) -> list[Slot]:
    """The render outputs the config lists (config.screens: one with no
    list), numbered from 1, with their launch switches; no window yet.
    A later output's monitor given by name is an index from here on, by
    `scr`, and one no screen has is `missing`, as an index no
    screen has is, said in `notes`. Output 1's is
    `placement.settle`'s, since it always opens."""
    from . import config

    out = []
    for k, e in enumerate(config.screens(cfg or {})):
        sw = Switches(picture=bool(e["picture"]), dim=float(e["dim"]),
                      flip_x=bool(e.get("flip_x", False)), flip_y=bool(e.get("flip_y", False)))
        window = bool(e.get("window", True)) or k == 0
        name, monitor, said = placement.named(e["monitor"]), e["monitor"], ""
        if k and scr and name and window:
            monitor, said = placement.resolve(name, scr)
        out.append(Slot(k + 1, name=str(e["name"] or ""), switches=sw,
                        monitor=placement.index(monitor),
                        fullscreen=bool(e["fullscreen"]),
                        window=window,
                        syphon=str(e.get("syphon", "") or ""), ndi=str(e.get("ndi", "") or "")))
        if said:
            if monitor < 0:
                out[-1].missing = f'screen "{name}" is not connected'
            if notes is not None:
                tail = " — not opened" if monitor < 0 else ""
                notes.append(f"config: {out[-1].label}: monitor = {name!r} {said}{tail}")
    return out


def _take_rows(slots: list[Slot], want: Wanted) -> list[Slot]:
    """What the display rows want (`displays.wanted`) on the slots, for this launch: one slot
    for every output there can be, so `output.N.*` never appear mid-run, with N kept
    (a wire names it). A slot's first display has its `win` and flips, its others go on
    `also`, and with no display it has no window, publishing if the config has it publish.
    Its name, mutes, dim and what it publishes stay the config's."""
    slots = [*slots, *(Slot(n) for n in range(len(slots) + 1, MAX_OUTPUTS + 1))]
    for sl in slots:
        shows = want.renders.get(sl.n)
        sl.missing = ""
        if not shows:
            sl.monitor, sl.fullscreen = -1, False
            sl.window = not (sl.syphon or sl.ndi)
            away = want.away.get(sl.n)
            if sl.window and away:
                sl.missing = f"its display is not connected ({', '.join(away)})"
            continue
        first, *more = shows
        sl.window, sl.monitor, sl.fullscreen, sl.display = True, first.index, first.fullscreen, first.display
        sl.switches.flip_x, sl.switches.flip_y = first.flip_x, first.flip_y
        sl.also = [Also(o.display, o.index, o.fullscreen, flip_x=o.flip_x, flip_y=o.flip_y)
                   for o in more]
    return slots


NOTHING_TO_PUBLISH = "window = false and nothing to publish (no syphon or ndi)"


CASCADE = 40     # px: a later output's default spot, down and right of the one before


def _later_rect(slot: Slot, k: int, scr, renders: list,
                taken: list) -> tuple[tuple | None, str]:
    """Where a later output (`k` ≥ 1, its place in the list from 0) opens,
    or (None, why) when its screen is not connected: an index
    no connected screen has means that output is not opened at all — a
    window landing on the laptop over the controls is worse than none.
    A default spot another output already has (`taken`, their top-left
    corners) is moved down and right by CASCADE until it is free."""
    n = len(scr)
    if slot.monitor >= n:
        have = "0" if n == 1 else f"0–{n - 1}"
        slot.missing = f"screen {slot.monitor} is not connected"
        return None, (f"config: {slot.label}: monitor = {slot.monitor}, but {n} "
                      f"screen{'s are' if n != 1 else ' is'} connected ({have}) — "
                      "not opened")
    remembered = renders[k] if k < len(renders) else None
    rect, note = placement.place("render", RENDER_SIZE, scr, slot.monitor, remembered,
                                 what=slot.label)
    on = scr[slot.monitor] if slot.monitor >= 0 else scr[0]
    if tuple(rect) == placement.default_rect("render", RENDER_SIZE, on):
        # the default spot: cascaded, so it does not sit exactly on another output
        while tuple(rect[:2]) in taken:
            rect = (rect[0] + CASCADE, rect[1] + CASCADE, rect[2], rect[3])
    taken.append(tuple(rect[:2]))
    return rect, note


def _context_hints() -> None:
    """The one GL context every window asks for."""
    glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
    glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
    glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
    glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, True)


def _root_window():
    """The window that holds the renderer's context, hidden,
    never destroyed until the app exits, so no unplugged display can take the
    context or the picture with it. No samples: MSAA is the renderer's own
    framebuffers' (`outputs.FRAME_SAMPLES`). Every other window shares with it.
    Its swap never waits, so it paces nothing (`pacing.py`), and nothing is ever
    drawn on it."""
    _context_hints()
    glfw.window_hint(glfw.SAMPLES, 0)
    glfw.window_hint(glfw.TRANSPARENT_FRAMEBUFFER, False)
    glfw.window_hint(glfw.VISIBLE, False)
    win = glfw.create_window(*ROOT_SIZE, f"{TITLE} — root", None, None)
    glfw.window_hint(glfw.VISIBLE, True)
    if not win:
        glfw.terminate()
        raise SystemExit("could not create the render context's window")
    return win


def _open_also(slots: list[Slot], scr: list, seen: dict, root, notes: list[str]) -> None:
    """Each output's further displays: a window like a later output's, in the root's
    share group. One that won't open is said and goes, and the output's others stand."""
    for slot in slots:
        kept = []
        for also in slot.also:
            rect, note = placement.place("render", RENDER_SIZE, scr, also.monitor,
                                         placement.spot(seen, also.display, slot.n), what=slot.label)
            if note:
                notes.append(note)
            also.win = glfw.create_window(*rect[2:], f"{TITLE} — {also.display}", None, root)
            if not also.win:
                notes.append(f"output: {slot.label} on {also.display}: its window could not be "
                             "created — not opened")
                continue
            glfw.set_window_pos(also.win, *rect[:2])
            kept.append(also)
        slot.also = kept


def _windows(overlay: bool = False, cfg: dict | None = None, home: Path | None = None,
             root=None, want: Wanted | None = None, control: bool = True):
    """The GLFW windows on one shared GL context, `root`'s (`_root_window`):
    the render outputs and, with `control`, a control window (else None; a
    panel's window is its process's own). Returns (slots, control window): one
    `outputs.Slot` per output the config lists (one with no list),
    `slot.win` its window — or None, with `slot.missing` saying
    why, for a later output whose screen is not connected. Output 1
    always opens. Created in this order: output 1, the controls,
    then the later outputs.

    `overlay` is the config's ``output.overlay``: only
    then is output 1's framebuffer transparent. A later output is never
    transparent and has its own title. No window has MSAA: each only shows the
    frame, multisampled before it gets there.

    Where they open is placement.py's say: ``output.monitor`` /
    ``control_monitor`` in `cfg` (with a list, `config.load` put output 1's
    entry there) and each later output's ``monitor``, else where they were
    (`home`'s kept places, one render entry per output), else the default
    spots on the primary screen — a later output's cascaded from output
    1's. Its notes go to stderr and `cfg["notes"]` (the SYSTEM page). With
    no screens no position is set and every output opens.

    `want`: what the display rows say, in place of the config's screens: where
    each opens and whether it does. Output 1 too: with no display it has no window. The
    config then says only each output's name, mutes, dim and what it publishes. With no
    screens at all, none has a window, until one comes. With no `want` (`--laptop`), the
    config alone decides.

    DEBT: panel-window-ignores-display-rows"""
    scr = placement.screens(glfw)
    oc = (cfg or {}).get("output", {})
    oc = oc if isinstance(oc, dict) else {}
    if want is not None:
        one = want.renders.get(1)
        oc["monitor"] = one[0].index if one else -1
        oc["fullscreen"] = one[0].fullscreen if one else False
        where = want.control or want.floats
        oc["control_monitor"] = where.index if where else -1
    # a name in the config is an index from here on, said once
    said = placement.settle(oc, scr) if scr else []
    slots = _slots(cfg, None if want is not None else scr, said)
    if want is not None:
        slots = _take_rows(slots, want)
        said += want.notes
    first_opens = want is None or bool(slots[0].display)
    render_rect = ctrl_rect = None
    seen: dict = {}
    later_rects: list = [None] * len(slots)
    notes: list[str] = []
    # a publish-only output never has a window, so no screen
    # or spot is looked for; one with nothing to publish is not drawn either
    idle = []
    for slot in slots[1:]:
        if slot.publish_only and not (slot.syphon or slot.ndi):
            slot.missing = NOTHING_TO_PUBLISH
            idle.append(f"output: {slot.label}: {slot.missing} — not drawn")
    if scr:
        try:
            seen = placement.load(home) if home is not None else {}
            renders = seen.get("render") or [None]
            if want is not None:
                renders = [placement.spot(seen, sl.display, sl.n) for sl in slots]
            n1 = ""
            if first_opens:
                render_rect, n1 = placement.place("render", RENDER_SIZE, scr,
                                                  oc.get("monitor", -1), renders[0])
            n2 = ""
            if control:
                ctrl_rect, n2 = placement.place("control", CONTROL_SIZE, scr,
                                                oc.get("control_monitor", -1), seen.get("control"))
            notes += [n1, n2]
            taken = [tuple(render_rect[:2])] if render_rect else []
            for k, slot in enumerate(slots[1:], start=1):
                if slot.publish_only or slot.missing or (want is not None and not slot.display):
                    continue
                later_rects[k], n = _later_rect(slot, k, scr, renders, taken)
                notes.append(n)
        except Exception as e:  # noqa: BLE001 — a file nobody foresaw must not stop a launch
            render_rect = placement.default_rect("render", RENDER_SIZE, scr[0]) if first_opens else None
            ctrl_rect = placement.default_rect("control", CONTROL_SIZE, scr[0]) if control else None
            notes = [_err("placement", e) + " — the windows open at their default spots"]
            for k, slot in enumerate(slots[1:], start=1):
                if slot.publish_only or (want is not None and not slot.display):
                    continue
                if slot.monitor >= len(scr):        # a screen that is not connected is missing
                    slot.missing = f"screen {slot.monitor} is not connected"
                if not slot.missing:
                    r = placement.default_rect("render", RENDER_SIZE, scr[0])
                    later_rects[k] = (r[0] + CASCADE * k, r[1] + CASCADE * k, r[2], r[3])
    for note in filter(None, [*said, *notes, *idle]):
        print(note, file=sys.stderr)
        if cfg is not None:
            cfg.setdefault("notes", []).append(note)
    if scr:
        # …and the config is left saying what was done: an index no screen
        # has (or no number at all) is −1 from here on, as the note above
        # said, so `Output.monitor` cannot carry it further
        for key in ("monitor", "control_monitor"):
            if key in oc:
                oc[key] = placement.index(oc[key], len(scr))
    slots[0].monitor = placement.index(oc.get("monitor", -1))
    render_size = render_rect[2:] if render_rect else RENDER_SIZE
    ctrl_size = ctrl_rect[2:] if ctrl_rect else CONTROL_SIZE
    _context_hints()
    glfw.window_hint(glfw.SAMPLES, 0)
    # creation-time hints: only when the config asks for overlay does the
    # framebuffer keep alpha so overlay mode can clear to see-through (the
    # other modes clear opaque, and the renderer keeps every pixel at alpha
    # 1 there); otherwise the window is opaque whatever is
    # drawn, for the Pepper's Ghost glass.
    # Fullscreen must not minimise when the control window takes focus
    # (overlay.py).
    glfw.window_hint(glfw.TRANSPARENT_FRAMEBUFFER, bool(overlay))
    glfw.window_hint(glfw.AUTO_ICONIFY, False)
    render_win = None
    if first_opens:
        render_win = glfw.create_window(*render_size, TITLE, None, root)
        if not render_win:
            glfw.terminate()
            raise SystemExit("could not create the render window")
    # the control window is an ordinary opaque window; the shared context
    # lets both sides see the same buffers, textures and programs
    glfw.window_hint(glfw.TRANSPARENT_FRAMEBUFFER, False)
    ctrl_win = None
    if control:
        ctrl_win = glfw.create_window(*ctrl_size, f"{TITLE} — controls", None, root)
        if not ctrl_win:
            glfw.terminate()
            raise SystemExit("could not create the control window")
    # by default: render left, controls flush right on the primary screen's
    # work area; they overlap on a narrow laptop screen until one goes to a
    # projector (placement.default_rect)
    if render_rect and render_win:
        glfw.set_window_pos(render_win, *render_rect[:2])
    if ctrl_rect:
        glfw.set_window_pos(ctrl_win, *ctrl_rect[:2])
    slots[0].win = render_win
    # the later outputs: in the root's share group (they
    # sample its frame textures), opaque, no MSAA, never minimised when
    # another window takes focus — the hints above still hold
    # (TRANSPARENT_FRAMEBUFFER off, SAMPLES 0, AUTO_ICONIFY off)
    for k, slot in enumerate(slots[1:], start=1):
        if slot.missing or slot.publish_only or (want is not None and not slot.display):
            continue
        rect = later_rects[k]
        size = rect[2:] if rect else RENDER_SIZE
        title = f"{TITLE} — {slot.name or f'output {slot.n}'}"
        win = glfw.create_window(*size, title, None, root)
        if not win:
            slot.missing = "its window could not be created"
            note = f"output: {slot.label}: {slot.missing} — not opened"
            print(note, file=sys.stderr)
            if cfg is not None:
                cfg.setdefault("notes", []).append(note)
            continue
        slot.win = win
        if rect:
            glfw.set_window_pos(win, *rect[:2])
    if want is not None:
        more: list[str] = []
        _open_also(slots, scr, seen, root, more)
        for note in more:
            print(note, file=sys.stderr)
            if cfg is not None:
                cfg.setdefault("notes", []).append(note)
    return slots, ctrl_win


def _overlay_allowed(cfg: dict) -> bool:
    """Overlay mode exists only when ``output.overlay`` is true
    (config.DEFAULTS: false)."""
    return bool(cfg.get("output", {}).get("overlay", False))


def _make_output(win, reg: Registry, cfg: dict) -> Output:
    """The render window's output settings, seeded from config."""
    # the store's output namespace
    oc = cfg.get("output", {})
    out = Output(win, GlfwBackend(glfw), allowed=_overlay_allowed(cfg))
    out.register(reg)
    # a screen index, or −1: `_windows` has already put −1 in place of an
    # index no connected screen has and made a name its index (and placement
    # said so), `config.load` put −1
    # in place of anything neither a number nor a name — and a cfg that came
    # by neither road must not stop the launch here either
    out.monitor = placement.index(oc.get("monitor", -1))
    out.fullscreen = bool(oc.get("fullscreen", False))
    out.render = render_index(oc.get("render", RENDER_DEFAULT))
    if oc.get("on_start", False) and not out.allowed:
        print("output: on_start asks for overlay, but output.overlay is false — "
              "the window stays opaque", file=sys.stderr)
    out.overlay = bool(oc.get("on_start", False)) and out.allowed
    out.passthrough = bool(oc.get("passthrough", True))
    # a `bg` that is no number: config.load says so and keeps the default,
    # and a cfg that came another road falls back too
    from .config import number

    bg, alpha = number(oc.get("bg", 0.0)), number(oc.get("alpha", 1.0))
    out.bg = 0.0 if bg is None else bg
    out.alpha = 1.0 if alpha is None else alpha
    return out


def _later_output(slot: Slot) -> Output:
    """A later render output's window settings: its screen
    and fullscreen from its config entry (no params — the
    output.* params are output 1's), never overlay; `apply()` runs each
    frame as output 1's does."""
    out = Output(slot.win, GlfwBackend(glfw), allowed=False)
    out.monitor = placement.index(slot.monitor)
    out.fullscreen = bool(slot.fullscreen)
    return out


def _also_output(also: Also) -> Output:
    """A further display's window settings, as a later output's."""
    out = Output(also.win, GlfwBackend(glfw), allowed=False)
    out.monitor = placement.index(also.monitor)
    out.fullscreen = bool(also.fullscreen)
    return out


def _promote(slot: Slot, also: Also) -> None:
    """A further display takes over as `slot`'s first: its flips become the ones the output is
    drawn with, as what a first display has."""
    slot.win, slot.presenter, slot.display = also.win, also.presenter, also.display
    slot.monitor, slot.fullscreen, slot.missing = also.monitor, also.fullscreen, ""
    slot.switches.flip_x, slot.switches.flip_y = also.flip_x, also.flip_y


def _outputs_now(slots: list[Slot]) -> list:
    """Every open window's `Output`, output 1's first: applied once a frame."""
    return [*(sl.output for sl in slots if sl.output is not None),
            *(a.output for sl in slots for a in sl.also)]


def _slot_windows(slots: list[Slot]) -> list:
    """Every window the outputs have, in slot order: the first in the list paces."""
    return [w for sl in slots if sl.opened for w in (sl.win, *(a.win for a in sl.also))]


def _open_presenters(slots: list[Slot], root, make_context=None, notes: list | None = None) -> None:
    """Each output's `Presenter`, on its own window's context, none waiting
    for its screen: `Pacer.choose` says which one does (two waiting
    swaps a frame halve the rate: 121 fps against 60–81 measured). A later
    output that will not build is closed and counts as not opened, its
    `missing` saying why (`notes`, the SYSTEM page): a window that is never
    drawn would show garbage and fool the watch. The others
    go on. Output 1 always opens, so its failing stops the launch, as its
    context failing always has. Leaves the root's context current."""
    make = make_context or moderngl.create_context
    for slot in slots:
        if not slot.opened:
            continue
        try:
            glfw.make_context_current(slot.win)
            glfw.swap_interval(0)
            slot.presenter = Presenter(make())
        except Exception as e:
            glfw.make_context_current(root)
            if slot is slots[0]:
                raise
            _quiet(lambda w=slot.win: glfw.destroy_window(w))
            slot.win, slot.presenter = None, None
            slot.missing = f"its GL context would not open ({_err('presenter', e)})"
            note = f"output: {slot.label}: {slot.missing} — not opened"
            print(note, file=sys.stderr)
            if notes is not None:
                notes.append(note)
    for slot in slots:
        kept = []
        for also in slot.also:
            try:
                glfw.make_context_current(also.win)
                glfw.swap_interval(0)
                also.presenter = Presenter(make())
                kept.append(also)
            except Exception as e:  # noqa: BLE001 — as a later output: the others go on
                glfw.make_context_current(root)
                _quiet(lambda w=also.win: glfw.destroy_window(w))
                note = (f"output: {slot.label} on {also.display}: its GL context would not open "
                        f"({_err('presenter', e)}) — not opened")
                print(note, file=sys.stderr)
                if notes is not None:
                    notes.append(note)
        # a first display that wouldn't build: the next takes over, so no window that's fine
        # goes undrawn, and the output still has its picture
        if not slot.opened and kept:
            _promote(slot, kept.pop(0))
        slot.also = kept
    glfw.make_context_current(root)


def _open_publishers(slots: list[Slot], ctx, notes: list | None = None, syphon=None) -> None:
    """Each drawn output's publishers (media/publish.py), made
    with the render context current (`syphon` makes a Syphon one,
    `publish.syphon_maker`); a publisher that cannot open says so on its
    SYSTEM line, and every failure is said once in `notes` (the
    config's). A publish-only output gets its offscreen target, a
    published window its tap (`outputs.Offscreen`)."""
    for slot in slots:
        if not slot.drawn:
            continue
        slot.publishers = publish.open_for(slot, ctx, {"syphon": syphon} if syphon is not None else None, notes)
        if slot.publish_only:
            slot.offscreen = Offscreen(ctx)
        elif slot.publishers:
            slot.tap = Offscreen(ctx)


def _close_publishers(win, slots: list[Slot]) -> None:
    """Both exits: every publisher closed (an NDI sender's thread joined)
    and the offscreen targets freed, with the render context (the root's,
    `win`) current — their GL objects are its."""
    _quiet(lambda: glfw.make_context_current(win))
    publish.close_all(slots)
    for slot in slots:
        for off in (slot.offscreen, slot.tap):
            if off is not None:
                _quiet(off.release)
        slot.publishers, slot.offscreen, slot.tap = [], None, None


def _gl_flush() -> None:
    """glFlush in the current context: a presenter's context samples the
    renderer's frame textures, and without the flush it sees last frame's
    (measured: 199 of 200 frames late). `_say_gl_error` has taken
    anything pending, so a `GLError` here is the flush's own."""
    from OpenGL import GL

    GL.glFlush()


def _say_gl_error(ctx, watch) -> None:
    """What the frame left pending in the render context, told to the watch, not
    raised: moderngl doesn't check, so PyOpenGL's next call would blame the flush
    for it. GL_OUT_OF_MEMORY is one of these, so it mustn't vanish."""
    for _ in range(4):                     # a driver may hold several flags
        err = ctx.error
        if err == "GL_NO_ERROR":
            return
        if watch is not None:
            watch.gl_error(err)


def _bands(audio) -> tuple[float, ...]:
    """The lanes of the analyzer a desk controls (`AudioEngine.controls`, the
    lowest id's) normalized, or () while it rests or there is none. Never
    raises: it feeds a picture, not a control."""
    try:
        find = getattr(audio, "controls", None)
        lst = find() if find is not None else None
        if lst is None or not lst.live:
            return ()
        return tuple(float(v) / CEIL for v in lst.chain.lanes)
    except Exception:  # noqa: BLE001 — a missing band is a dark bar, not a crash
        return ()


def _also_handoff(sl: Slot, v: OutputDraw, also: Also, first: Slot, frame_tex, frame_size) -> Handoff | None:
    """What a further display of `sl` is given: the same picture, in its own window's
    shape, with its own flips. Output 1's picture is whole on the frame target with its first
    display's flips in it, so the rest is what's left to undo; opaque, as overlay is that
    window's alone. Another output's is its `Handoff`, whose mix was drawn for its first
    display (`Handoff.mix_flip`)."""
    fl = (also.flip_x, also.flip_y)
    sw = (bool(sl.switches.flip_x), bool(sl.switches.flip_y))
    off = (fl[0] != sw[0], fl[1] != sw[1])
    if sl is first:
        return Handoff(frame_tex, frame_size, fit(frame_size, also.size), flip=off)
    ho = v.handoff
    if ho is None:
        return None
    rect = fit(ho.frame_size, also.size)
    return replace(ho, rect=rect, flip=fl, mix_flip=off,
                   mix_viewport=_mix_viewport(ho.mix, ho.frame_size, rect))


def _mix_viewport(mix, frame_size, rect) -> tuple[int, int, int, int] | None:
    """Where to lay `mix`, the other deck's whole picture at the first display's shape, so its
    frame lands on `rect`, this window's: it may stick out past the window, where nothing is
    but its bars. None with no mix on."""
    if mix is None:
        return None
    ix, iy, iw, ih = fit(frame_size, mix.size)
    if iw <= 0 or ih <= 0:
        return None
    sx, sy = rect[2] / iw, rect[3] / ih
    return (round(rect[0] - ix * sx), round(rect[1] - iy * sy),
            round(mix.size[0] * sx), round(mix.size[1] * sy))


def _surfaced(ho: Handoff | None, display: str, surfaces) -> Handoff | None:
    """`ho` with the surface of the display it is presented on (`surfacelist.SurfaceList.shown`),
    or `ho` itself when that changes nothing."""
    if ho is None or surfaces is None:
        return ho
    s, card, marks = surfaces.shown(display)
    if s.identity and not card and not marks:
        return ho
    return replace(ho, surface=s, testcard=card, marks=marks,
                   card_grid=surfaces.card(display) if card else ())


def _draw_render(renderer, ctx, s, slots: list[Slot], root: Root, watch=None, flush=None,
                 preview=None, monitor=None, fade=None, panel_deck=None, surfaces=None,
                 recorder=None, thumbs=None, shared=None, syphon=None) -> None:
    """One render frame onto every output; the picture depends on no display:

    1. the root's context current; the stranded-target check; the handover,
       if the pacing window should change (`Pacer.choose`);
    2. an `OutputDraw` per output — output 1 on the root's frame target (`Root.frame`,
       at its window's framebuffer size, or the last known with no window),
       each later one with its presenter and its framebuffer's size, or
       a publish-only one on its offscreen target at the render
       cap's size ("full": output 1's framebuffer), in their list order;
       each published one carries its publishers (and its tap). Output 1's view
       says `FRAME_SAMPLES`: an offscreen target can't, so the scene's MSAA
       would go without it;
    3. `renderer.draw_outputs`: output 1 drawn whole, a `Handoff` left for
       the others;
    4. glFlush in the root's context;
    5. each window, in its own `try`, the pacing one last: current, `present`
       (output 1's, its target 1:1), swap (only the pacing one waits). A later
       output's raising sets its slot's `error` and tells the watch; the frame
       goes on;
    6. the root's context current, whatever happened.

    **A window swaps only a whole picture it was just given.** A draw that raises, a
    view that caught a draw's error (`OutputDraw.exc`: its target is half-drawn, or its
    ground), or a present that raises leaves it on its last frame, as `frame` promises;
    the slot's `error` says why. With nothing swapped the timer paces (`Pacer`).

    What output 1's view caught, and output 1's own present raising, are raised after
    the others were presented, so they reach `RenderWatch.failed` and the red banner:
    the operator's one warning that the main picture has stopped. A further display of an
    output (`Slot.also`) takes its output's picture as step 5 does, and is one more
    present; its failing is said on its own row. `preview` (an `outputs.Preview`), when
    the GRAPH page asked for it, rides on output 1's view as one more
    publisher — through output 1's own tap, else its own — and is flushed
    for the control window as a presenter's frame is. With a picture wired
    into `canvas.image` the preview is that picture instead, made by the
    renderer (`Renderer.canvas_tex`), and output 1 gets no copy for it.

    `fade` (a `deck.Fade`). At `output.xfade` 0, exactly the
    above. Above 0, before output 1's draw, deck 2 draws every output
    offscreen (`Fade.draw`) and each view carries its picture to the mix
    pass, so every presenter, publisher and panel inset shows the mix.

    `panel_deck`, the deck the panel is on. Off air, the page's
    backdrop is that deck's picture (`Fade.preview`), not output 1's, and a look
    just landed there is drawn once small (`Fade.warm`). Output 1 then rides
    `monitor` (another `Preview`, the page's inset of what is on air) when the
    page asked for it.

    `surfaces` (a `surfacelist.SurfaceList`): each window is presented through the surface
    of the display it is on (`Handoff.surface`, step 5), after the publishers took the
    picture, so what is published is never one projector's calibration.

    `recorder` (a `media.record.Recorder`): its start or stop asked since the last frame
    is carried out at step 1; while it records it rides on output 1's view as one more
    publisher, through output 1's tap, else its own, so the file is what output 1 shows.

    `shared` (a `media.shared.Shared`): the pictures clients in other processes asked
    for. While one holds output 1's, it rides output 1's view as one more publisher,
    through output 1's tap, else its own; after the draw, the node atlases asked for are
    drawn and published, and the pictures no client holds any more are let go.

    `thumbs` (a `patchthumb.PatchThumbs`): the patches' thumbnails, taken at the frame's
    start (`begin_frame`: last frame's snapshots collected, the library's asks handed to
    their decks' renderers). A deck drawn this frame begins its snapshot at its frame's
    end; the deck off air, when it waits for one and neither a fade nor the panel's
    backdrop draws it, is drawn once for it (`Fade.snapshot`)."""
    first = slots[0]
    # overlay mode's cut-through is the floating window's, output 1's
    renderer.cut_through = bool(getattr(first.switches, "cut_through", True))
    glfw.make_context_current(root.win)
    # the NDI and Syphon on/off asks (MEDIA ▸ Live, a client's), made so with the render
    # context current
    for sl in slots:
        if publish.asked(sl):
            publish.take_ask(sl, ctx, Offscreen, make_syphon=syphon)
    if recorder is not None:
        recorder.take(ctx)
    # the frame target, bound explicitly every frame: the renderer draws into
    # whatever is bound, and a frame that once left another offscreen
    # framebuffer bound froze the picture with no error.
    # draw_outputs puts its target back; the check is the alarm.
    stranded = ctx.fbo
    if (stranded is not None and stranded.glo != 0 and stranded is not root.frame.fbo
            and watch is not None):
        watch.stranded(stranded.glo)
    presented = [sl for sl in slots if sl.opened and sl.presenter is not None]
    pacer = root.pacer
    pacer.choose(_slot_windows(presented), root.win)
    # output 1's own size and DPI (a 1080p projector next to a retina laptop); with no display
    # on it, the first that shows anything's, each frame: a window goes fullscreen, or is moved
    # (a display that dropped a moment ago may be back: nothing resizes for it yet)
    measured = None if root.hold_size else first if first.opened else next(iter(presented), None)
    if measured is not None:
        root.measure(glfw.get_window_size(measured.win), glfw.get_framebuffer_size(measured.win))
    w, h = root.logical
    fbw, fbh = root.size
    first.size = (fbw, fbh)
    offscreen = [sl for sl in slots[1:] if sl.publish_only and sl.offscreen is not None]
    shot_off = (thumbs is not None
                and thumbs.begin_frame(fade.off_air if fade is not None else None))
    wanted = preview is not None and preview.take()
    panel_off = fade is not None and panel_deck is not None and panel_deck is fade.off_air
    off_preview = wanted and panel_off
    shown_to_panel = wanted and not panel_off
    # a picture wired into `canvas.image` is the page's backdrop: the deck's
    # renderer makes it (`Renderer.canvas_tex`), and output 1 is not copied
    # for it — the page's Output 1 node then reads `monitor`, as off air
    wired = getattr(renderer, "canvas_wired", None)
    wired_now = not panel_off and wired is not None and wired()
    own = shown_to_panel and wired_now
    renderer.canvas_wanted = own
    if preview is not None and not panel_off:
        preview.own = wired_now
    watched = (panel_off or wired_now) and monitor is not None and monitor.take()
    pubs, tap = first.publishers, first.tap
    if (shown_to_panel and not own) or watched:
        pv = monitor if watched else preview
        pubs, tap = [*pubs, pv], tap if tap is not None else pv.tap
    if recorder is not None and recorder.on:
        pubs, tap = [*pubs, recorder], tap if tap is not None else recorder.tap
    onair = shared.onair(ctx, Offscreen) if shared is not None else None
    if onair is not None:
        pubs, tap = [*pubs, onair], tap if tap is not None else onair.tap
    try:
        target = root.frame.fit((fbw, fbh))
        target.use()
        ctx.viewport = (0, 0, fbw, fbh)
        views = [OutputDraw(first.switches, (fbw, fbh), target=target,
                      bg_alpha=getattr(renderer, "bg_alpha", 1.0), viewport=(0, 0, fbw, fbh),
                      publish=pubs, tap=tap, samples=FRAME_SAMPLES)]
        shown = [(first, views[0])] if first in presented else []   # (slot, view): the windows
        pub_size = getattr(renderer, "max_frame", None) or (fbw, fbh)
        for sl in slots[1:]:
            if sl in presented:
                sl.size = tuple(int(v) for v in glfw.get_framebuffer_size(sl.win))
                views.append(OutputDraw(sl.switches, sl.size, presenter=sl.presenter,
                                  publish=sl.publishers, tap=sl.tap))
                shown.append((sl, views[-1]))
            elif sl in offscreen:
                sl.size = (int(pub_size[0]), int(pub_size[1]))
                views.append(OutputDraw(sl.switches, sl.size, target=sl.offscreen.fit(sl.size),
                                  publish=sl.publishers))
        if fade is not None:
            fade.begin_frame()
            if fade.k > 0.0 or fade.warm_deck is not None or off_preview or shot_off:
                lw, lh, dpr = max(w, 1), max(h, 1), fbw / max(w, 1)
                fade.warm(lw, lh, dpr, first.switches, FRAME_SAMPLES)
                if fade.k > 0.0:
                    fade.draw(views, lw, lh, dpr, FRAME_SAMPLES)
                if off_preview:
                    off_preview = fade.preview(preview, lw, lh, dpr, (fbw, fbh), first.switches)
                if shot_off:
                    fade.snapshot(lw, lh, dpr, (fbw, fbh), first.switches)
                target.use()                      # the frame target again, with its viewport
                ctx.viewport = (0, 0, fbw, fbh)
        renderer.draw_outputs(s, max(w, 1), max(h, 1), fbw / max(w, 1), views)
        if own and preview is not None:
            preview.publish(getattr(renderer, "canvas_tex", None), 0.0)
        if shared is not None:
            shared.frame(ctx)
        _say_gl_error(ctx, watch)
        if presented or shown_to_panel or watched or off_preview:
            (flush or _gl_flush)()
        lost = None                     # output 1's present, raised after the others had theirs
        for sl, v in shown:
            for also in sl.also:            # (never the pacing window: its slot's first would be)
                also.error = v.error
                try:
                    fbx, fby = glfw.get_framebuffer_size(also.win)
                    also.size = (int(fbx), int(fby))
                    ho = _surfaced(_also_handoff(sl, v, also, first, root.frame.tex, (fbw, fbh)),
                                   also.display, surfaces)
                    if v.exc is not None or ho is None or min(also.size) <= 0:
                        continue
                    glfw.make_context_current(also.win)
                    also.presenter.present(ho, also.size)
                    glfw.swap_buffers(also.win)
                except Exception as e:  # noqa: BLE001 — as a later output
                    also.error = _err("present", e)
                    if watch is not None:
                        watch.output_failed(f"{sl.label} on {also.display}", e)
        for sl, v in sorted(shown, key=lambda p: p[0].win is pacer.owner):
            # output 1's picture is already whole on the frame target: flip, hands,
            # mix and dim are in it, so its window only shows it, 1:1
            ho, size = v.handoff, sl.size
            if sl is first:
                rect = (0, 0, fbw, fbh)
                if root.hold_size:
                    # its first display is away a moment: this one shows the frame in its own shape
                    wx, wy = glfw.get_framebuffer_size(sl.win)
                    size = (int(wx), int(wy))
                    rect = fit((fbw, fbh), size)
                ho = Handoff(root.frame.tex, (fbw, fbh), rect, bg_alpha=v.bg_alpha)
            ho = _surfaced(ho, sl.display, surfaces)
            sl.error = v.error
            if v.exc is not None or ho is None or size[0] <= 0 or size[1] <= 0:
                continue                # a failed or empty picture: it holds what it shows
            try:
                glfw.make_context_current(sl.win)
                sl.presenter.present(ho, size)
                glfw.swap_buffers(sl.win)
                if sl.win is pacer.owner:
                    pacer.swapped()
            except Exception as e:  # noqa: BLE001 — one output must not take the frame down
                sl.error = _err("present", e)
                if sl is first:
                    lost = e
                elif watch is not None:
                    watch.output_failed(sl.label, e)
        if views[0].exc is not None:
            raise views[0].exc
        if lost is not None:
            raise lost
    finally:
        glfw.make_context_current(root.win)


def _desk_table(reg: Registry, table: Bindings) -> Bindings:
    """The app's binding table, with the desk's own params declared on it
    and knob smoothing at the app's default. Called
    before `library.attach`, like every shared meta param's registration, so
    `desk.slew` exists when the meta controller's values land: one that
    holds a number keeps it (0 included), one that holds none takes 80 ms
    as the state it opened with — clean, and what "default" means. A bare
    `Bindings` (the tests', the probe's) stays at 0."""
    register_desk(reg, table)
    table.slew = SLEW_DEFAULT_S
    return table


def _hand_settings(reg: Registry, home: Path | None = None):
    """The hands setup as `hands.*` params — registered whether or not the
    tracker is on, so a loadable patch carries it either way: the Leap's
    options on this Mac (`devicesettings.settings`, ``devices.leap``) over the
    hands' defaults (`hands.core.filled_config`).
    The tracker's SDK is its program's (`leapsource`), so this costs nothing."""
    try:
        from . import hands
        mine = devicesettings.settings(home, devicesettings.LEAP)
        entry = {k: v for k, v in mine.items() if k not in devicesettings.DOCUMENTS}
        settings = hands.HandSettings.from_config(entry)
        hands.register(reg, settings)
        return settings
    except Exception as e:  # noqa: BLE001 — a bad hands setup must not stop the show
        print(f"hands: {e}", file=sys.stderr)
        return None


def _open_devices(cfg: dict, ctx: devices.Context, store: detected.DeviceSet,
                  clock=time.monotonic) -> devices.DeviceRegistry:
    """The device registry (devices.py) over what `store` lists — what is
    plugged in, the app's own and the meta controller's — from the first
    frame, every device opened behind its own entry, and watching the store
    for units arriving and the meta controller's devices changing. One that
    would not open (a hands device's `tape` that is
    missing) is said on stderr and in `cfg["notes"]`, which the SYSTEM page
    lists and the HANDS page shows in place of "tracker off", and is tried
    again on the Ports schedule. The first look for MIDI ports is made here,
    before any frame, as it takes up to a second."""
    store.detector.look()
    entries, problems, said = store.checked()
    cfg.setdefault("notes", []).extend([*problems, *said])
    reg = devices.DeviceRegistry(entries, ctx, clock=clock,
                                 notes=cfg.setdefault("notes", []), store=store)
    reg.open_all()
    port_names()
    return reg


# torch is an ordinary dependency: `uv sync`
# installs it. A missing torch means the virtualenv was not synced.
FIRST_FRAME = "first frame {s:.1f} s after launch"   # said once, to stdout (the engine's log)
DREAM_SETUP = "run `uv sync`, then launch with `uv run hyperspace`"


def dream_error(e: Exception) -> str:
    """What the panel says when the dream worker would not start: torch
    missing gets the setup commands (README "Dream worker")."""
    mod = (getattr(e, "name", "") or "").split(".")[0] if isinstance(e, ImportError) else ""
    if mod in ("torch", "torchvision"):
        return f"dream worker off: {mod} is not installed — {DREAM_SETUP}"
    return f"dream worker off: {type(e).__name__}: {e}"[:200]


def _open_dream(cfg: dict) -> tuple[object | None, str]:
    """The dream worker (dream.py, torch), only when dream.enabled; with
    the reason it is off when it would not start (the red banner and the
    SYSTEM page say it), "" otherwise. It reads no
    registry — the dream effect hands it its knobs with each picture."""
    if not cfg.get("dream", {}).get("enabled", False):
        return None, ""
    try:
        from . import dream
        return dream.DreamWorker(cfg["dream"]), ""
    except Exception as e:  # noqa: BLE001 — no torch, no GPU: the plain tracer runs
        print(f"dream: {e}", file=sys.stderr)
        return None, dream_error(e)


def _open_style(cfg: dict) -> object | None:
    """The style worker (stylework.py), or None with style.enabled false. It costs
    nothing until a Style draws: its process, which imports torch, starts then, and
    what is wrong is said on the effect's node."""
    if not cfg.get("style", {}).get("enabled", False):
        return None
    from .stylework import StyleWorker
    return StyleWorker(cfg["style"])


def _open_transfer(cfg: dict) -> object | None:
    """The transfer worker (transferwork.py), or None with transfer.enabled false. As the
    style's, it costs nothing until a Transfer draws."""
    if not cfg.get("transfer", {}).get("enabled", False):
        return None
    from .transferwork import TransferWorker
    return TransferWorker(cfg["transfer"])


class Awake:
    """The Mac kept out of the screensaver, display sleep and idle system
    sleep while the app runs: macOS's own `caffeinate -d -i`, tied to this
    process with ``-w`` so it ends with us even after a crash or a kill -9.
    `close` ends it at a quit and before ⌘R's execv (same PID: the new
    image starts its own). Not macOS, or no caffeinate: nothing, with a
    note — never a dead launch."""

    CMD = "caffeinate"

    def __init__(self, pid: int | None = None, popen=subprocess.Popen,
                 which=shutil.which, platform: str = sys.platform) -> None:
        self.proc = None
        self.note = ""
        if platform != "darwin":
            self.note = "keep awake: not macOS — the OS's own sleep settings apply"
            return
        exe = which(self.CMD)
        if exe is None:
            self.note = "keep awake: no caffeinate on PATH — the screensaver can come on"
            return
        try:
            self.proc = popen([exe, "-d", "-i", "-w", str(os.getpid() if pid is None else pid)],
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
        except OSError as e:
            self.note = f"keep awake: caffeinate did not start ({e}) — the screensaver can come on"

    def close(self) -> None:
        if self.proc is not None:
            proc, self.proc = self.proc, None
            proc.terminate()
            proc.wait(timeout=1.0)     # reaped, so no zombie rides through ⌘R's execv


def _share_experiments(first: Registry, second: Registry, *, poi_cfg: dict) -> None:
    """The totem's and the poi's params on the second deck too,
    over the one state each: they are registered by the panel hook, which only
    the first deck runs, and neither is a shared meta group, so a pad or the panel
    on deck 2 would lose them. One state, one pad: what it holds of a look is of
    the deck its pad is on (`on_reg`) and goes no further."""
    if (state := totem.state_of(first)) is not None:
        totem.register(second, state)
    if (swing := poi.state_of(first)) is not None:
        poi.register(second, swing, poi_cfg)


def _open_awake(cfg: dict):
    """`Awake`, unless output.keep_awake is false (on by default)."""
    if cfg.get("output", {}).get("keep_awake", True) is False:
        return None
    awake = Awake()
    if awake.note:
        print(awake.note, file=sys.stderr)
    return awake


class Keys:
    """Edge detection and hold timing over polled key state, across the
    render windows and the panel sessions.

    A key counts as down when it is down in a render window, or in a panel
    window by what its session last said (`panels`, read once a frame by
    `begin`, ahead of the key rows: `surface.keys`, whose messages carry the
    panel's own typing and menu flags). A key a panel session pressed and let
    go between two frames is still pressed once. This is the `keys` the
    router's key rows read: pressed() is an edge, shift() / super() /
    control() the modifier state a "key:SHIFT+B" or "key:CONTROL+Z" row needs
    (routing.MODIFIERS). R and F1–F8 / ⇧F1–F8 are table rows; Cmd+R and ↑ / ↓
    stay in the loop (`frame`), Cmd+R claiming R's edge before the table reads
    it.
    """

    def __init__(self, render_win, more=(), panels: Callable[[], list] | None = None):
        self.render_win = render_win
        self.more = tuple(more)     # every other render window
        self.panels = panels        # every live panel session's keys (`ClientsDevice.panel_keys`)
        self.prev: dict[int, bool] = {}
        self.down_since: dict[int, float] = {}
        self._clear()

    def _clear(self) -> None:
        self.from_panels: frozenset[int] = frozenset()      # down in a panel window, and counting
        self.in_panels: frozenset[int] = frozenset()        # down in a panel window at all
        self.panel_presses: dict[int, int] = {}             # key → mods, pressed there since the last frame
        self.panel_mods = 0             # the modifiers of the panel press read last, else every one's
        self.panel_chords: list[tuple[str, frozenset[str]]] = []
        self.panel_where: bool | str | None = False

    def begin(self, now: float | None = None) -> None:
        """Once a frame, before any key is read: what every panel session
        holds down and pressed since the last frame (`PanelKeys`), its
        presses taken."""
        panels = getattr(self, "panels", None)
        got = panels() if panels is not None else []
        if not got:
            self._clear()       # no session left: nothing any of them said stands
            return
        at = time.monotonic() if now is None else now
        down: set[int] = set()
        raw: set[int] = set()
        presses: dict[int, int] = {}
        chords: list[tuple[str, frozenset[str]]] = []
        where, latest = False, -1.0
        for k in got:
            counts, held = k.held(at)
            down |= counts
            raw |= held
            for key, mods in k.take_presses():
                presses[key] = presses.get(key, 0) | mods
            chords += k.chords
            if k.at > latest:
                where, latest = k.where, k.at
        self.from_panels, self.in_panels = frozenset(down), frozenset(raw)
        self.panel_presses = presses
        # until a press is read, the modifiers every press was made with
        mods = -1
        for m in presses.values():
            mods &= m
        self.panel_mods = max(mods, 0)
        self.panel_chords, self.panel_where = chords, where

    def where(self) -> bool | str | None:
        """What ⌘Z goes by (`undo.where`): where the panel session heard
        last said the mouse is. False with none."""
        return getattr(self, "panel_where", False)

    def chords(self) -> list[tuple[str, frozenset[str]]]:
        """The panel sessions' own key rows as (key name, modifiers), for
        the engine's rows to settle a chord with (`Router.keys`)."""
        return getattr(self, "panel_chords", [])

    def _here(self, key: int) -> bool:
        """Down in one of this process's render windows."""
        if self.render_win is not None and glfw.get_key(self.render_win, key) == glfw.PRESS:
            return True
        return any(glfw.get_key(win, key) == glfw.PRESS for win in getattr(self, "more", ()))

    def _down(self, key: int) -> bool:
        return self._here(key) or key in getattr(self, "from_panels", ())

    def pressed(self, key: int) -> bool:
        """An edge: down now in a window here and not at the last ask, or
        pressed in a panel window since the last frame (a panel session's
        press is its own edge, never its held keys')."""
        here = self._here(key)
        was = self.prev.get(key, False)
        self.prev[key] = here or key in getattr(self, "in_panels", ())
        mods = getattr(self, "panel_presses", {}).pop(key, None)
        if here and not was:
            return True
        if mods is not None:
            self.panel_mods = mods
            return True
        return False

    def held(self, key: int, now: float) -> float:
        """Seconds the key has been continuously down at the frame's `now`;
        0.0 when up. The loop's clock, not one of its own."""
        if not self._down(key):
            self.down_since.pop(key, None)
            return 0.0
        return now - self.down_since.setdefault(key, now)

    def down(self, *keys: int) -> bool:
        return any(self._down(k) for k in keys)

    def _mod(self, bit: int, *keys: int) -> bool:
        return self.down(*keys) or bool(getattr(self, "panel_mods", 0) & bit)

    # the modifier state the routing table's key rows read ("key:SHIFT+B"); a
    # panel session's press counts with the modifiers it was made with: the
    # last one read's, or before any is read, those every one of them held
    def shift(self) -> bool:
        return self._mod(panel_keys.MOD_SHIFT, glfw.KEY_LEFT_SHIFT, glfw.KEY_RIGHT_SHIFT)

    def super(self) -> bool:  # the modifier's name, as the table spells it
        return self._mod(panel_keys.MOD_SUPER, glfw.KEY_LEFT_SUPER, glfw.KEY_RIGHT_SUPER)

    def control(self) -> bool:  # either Control key (Ctrl+Z)
        return self._mod(panel_keys.MOD_CONTROL, glfw.KEY_LEFT_CONTROL, glfw.KEY_RIGHT_CONTROL)


TURN_PER_PX = 0.005       # radians the mouse's drag turns its target a logical px


class Mouse:
    """Turn, move and scale a world object from the render window's mouse —
    no imgui to defer to. `target` is the object's node id (`shape.1`, a
    point cloud's `cloud.<n>`): the drags and the wheel write its pose's
    params (`world.pose_ids`).

    Buttons and cursor are polled; the wheel arrives by callback and is
    drained once per frame.
    """

    def __init__(self, win, reg: Registry, view: ViewState, switches=None,
                 pointer: Pointer | None = None, surface: Callable[[], Surface] | None = None,
                 target: str = SHAPE, hand: Hand | None = None):
        self.win = win
        self.hand = hand if hand is not None else Hand("window")       # whose commands its moves are
        self.target = target
        # output 1's switches: on a flipped output the cursor
        # is mirrored before use, so a drag and the wheel follow the picture
        self.switches = switches
        # output 1's first display's surface, asked each poll: the cursor is taken back
        # through it to the picture first, and off every slice it holds nothing
        self.surface = surface
        self.pointer = pointer      # the deck it is on; None: `reg`, always
        self.use(reg, view)
        self.drag = {"btn": None, "x": 0.0, "y": 0.0}
        self._wheel = 0.0
        if win is not None:         # (no display shows output 1: nothing to orbit from)
            self._listen(win)

    def aim(self, win) -> None:
        """Output 1's window now (its display came or went); a drag under way ends."""
        if win is self.win:
            return
        self.win = win
        self.drag = {"btn": None, "x": 0.0, "y": 0.0}
        if win is not None:
            self._listen(win)

    def _listen(self, win) -> None:
        """The wheel over `win`, while it's output 1's. A window that stops being one may be alive
        as a further display, and one may be destroyed, so it's filtered, never cleared."""
        glfw.set_scroll_callback(win, lambda w, dx, dy: self._on_scroll(w, dx, dy) if self.win is win else None)

    def use(self, reg: Registry, view: ViewState) -> None:
        """The pose params it writes (its target's, `world.pose_ids`) and the
        view it reads: `reg`'s. A target with none, or not in `reg`: nothing."""
        self.reg, self.view = reg, view
        ids = worlds.pose_ids(self.target) or {}
        got = {k: reg.get(pid) for k, pid in ids.items()}
        turn = [got.get(k) for k in worlds.TURN_KEYS]
        self.turn = [p for p in turn if p is not None] if all(p is not None for p in turn) else None
        self.zoom, self.pan_x, self.pan_y = got.get("scale"), got.get("x"), got.get("y")

    def _on_scroll(self, _win, _dx: float, dy: float) -> None:
        self._wheel += dy

    def camera(self) -> CameraState:
        """The camera its moves are measured through: that of the scene
        output 1 shows on the deck it is on (`Renderer.shown_camera`), the
        default camera with no deck or renderer."""
        deck = getattr(self.pointer, "deck", None)
        return shown_camera(getattr(deck, "renderer", None), self.view)

    def poll(self, shift: bool) -> None:
        if self.pointer is not None and self.pointer.deck.reg is not self.reg:
            self.use(self.pointer.deck.reg, self.pointer.deck.view)
        chosen = getattr(self.reg.get(f"{worlds.GROUP}.mouse_target"), "value", None) \
            if isinstance(self.reg, Registry) else None
        if isinstance(chosen, str) and chosen:
            self.target = chosen                     # (its control, `world.mouse_target`)
        # its target's params by id each frame: a node deleted and brought back
        # by an undo declares new param objects under the same ids
        self.use(self.reg, self.view)
        win, s, drag = self.win, self.view, self.drag
        hand = self.hand.on(self.pointer.deck if self.pointer is not None else Bare(self.reg))
        turn, zoom, pan_x, pan_y = self.turn, self.zoom, self.pan_x, self.pan_y
        # this frame's wheel, taken whatever happens: one queued while nothing
        # could take it never moves the next target
        wheel, self._wheel = self._wheel, 0.0
        if win is None or turn is None or zoom is None or pan_x is None or pan_y is None:
            drag.update(btn=None)       # (a drag held across it starts afresh)
            return                      # no window, or a target with no pose params
        x, y = glfw.get_cursor_pos(win)
        w, h = glfw.get_window_size(win)
        left = glfw.get_mouse_button(win, glfw.MOUSE_BUTTON_LEFT) == glfw.PRESS
        right = glfw.get_mouse_button(win, glfw.MOUSE_BUTTON_RIGHT) == glfw.PRESS
        # the cursor goes back through the surface only while it drags or zooms
        on = (surfaced(self.surface() if self.surface is not None else None, x, y, w, h)
              if left or right or wheel else (x, y))
        x, y = flipped(self.switches, *(on or (x, y)), w, h)
        left, right = left and on is not None, right and on is not None
        # shift+drag pans too — a trackpad has no right button to hold
        btn = "pan" if (right or (left and shift)) else "turn" if left else None
        if btn != drag["btn"]:
            drag.update(btn=btn, x=x, y=y)
        elif btn == "turn":
            # a trackball: a drag across turns the target about the world's
            # up, a drag down about its right, composed onto its orientation
            dx, dy = (x - drag["x"]) * TURN_PER_PX, (y - drag["y"]) * TURN_PER_PX
            if dx or dy:
                was = [float(p.base or 0.0) for p in turn]
                now = worlds.turned_vector(was, (dy, dx, 0.0))
                hand.nudge(*zip(turn, (b - a for a, b in zip(was, now, strict=True)), strict=True))
            drag.update(x=x, y=y)
        elif btn == "pan":
            # the pan is in world units: the shape's centre
            # follows the cursor
            unit = _px_per_unit(self.camera(), w, h)
            hand.nudge((pan_x, (x - drag["x"]) / unit), (pan_y, (y - drag["y"]) / unit))
            drag.update(x=x, y=y)
        if wheel:
            _zoom_about(zoom, pan_x, pan_y, s.nodes.get(self.target),
                        wheel, x, y, w, h, self.camera(), hand=hand)


def surfaced(surface: Surface | None, x: float, y: float, w: float,
             h: float) -> tuple[float, float] | None:
    """A cursor position in a window taken back through its display's surface to the
    picture it shows there (`surfaces.through`); None off every slice. No surface: as is."""
    if surface is None or surface.identity or w <= 0 or h <= 0:
        return x, y
    p = surfaces.through(surface, (x / w, y / h))
    return None if p is None else (p[0] * w, p[1] * h)


def flipped(switches, x: float, y: float, w: float, h: float) -> tuple[float, float]:
    """A cursor position in output 1's window, mirrored as its picture is
    (`Switches.flip_x` / `flip_y`); output 1's frame fills its
    window, so the window is the space to mirror in. No switches: as is."""
    if switches is not None and getattr(switches, "flip_x", False):
        x = w - x
    if switches is not None and getattr(switches, "flip_y", False):
        y = h - y
    return x, y


# ---- relative writers: the mouse, the sticks and ↑/↓ move a param by a
# delta each frame, as a controller's commands (surface/controller.py) — on the base, so a
# performer's offset rides on the move. The two helpers below are the moves with geometry of
# their own; they take Params and a view, so they run without a window.

def _zoom_about(zoom, pan_x, pan_y, placed, wheel: float, x: float, y: float,
                w: float, h: float, camera: CameraState | None = None, *, hand: On) -> None:
    """Wheel zoom about the cursor: keep the point under it fixed.

    The picture moves by the *effective* ratio, not the base's — a
    performer pinning the zoom at a stop means the wheel moves the return
    value and nothing on screen, so the pan must not move either. apply()
    runs later in the frame, so that ratio is predicted: the performer's
    share is a ratio on a log range, and the effective lands clamped.
    The centre is where the picture is (the effective pan); the
    correction lands on the pan's base like any other nudge. `placed`: the
    target's state (a `view.Placed`: its scale and position as drawn).
    `camera`: the camera the picture is seen through (`Mouse.camera`; None
    the default).
    """
    if placed is None:
        return
    shape = placed
    eff = min(max(shape.zoom, zoom.lo), zoom.hi)     # apply()'s clamp, to the last bit
    was = float(zoom.base)
    hand.nudge((zoom, was * (2.0 ** (wheel * 0.15) - 1.0)))
    ratio = float(zoom.base) / was
    factor = min(max(eff * ratio, zoom.lo), zoom.hi) / eff
    # the zoom scales the shape about the world origin and the
    # pan is in world units, so the point under the cursor is held in the
    # world (on the plane through the origin, where a unit is `unit` px)
    unit = _px_per_unit(camera, w, h)
    cx, cy = shape.pan
    if fractal.about_middle(shape):
        # inside a fractal the step takes the zoom about the middle of the
        # screen itself (`fractal.centre`): the wheel adds only the
        # move from the middle to the cursor, or the two pivots stack
        cx = cy = 0.0
    hand.nudge((pan_x, (cx - (x - w / 2) / unit) * (factor - 1)), (pan_y, (cy - (y - h / 2) / unit) * (factor - 1)))


def _px_per_unit(camera: CameraState | None, w: float, h: float) -> float:
    """Logical px a world unit spans at the origin through `camera` (None
    the default camera; `geometry.camera_px_per_unit`): how far a pan moves
    the shape on screen."""
    cam = DEFAULT_CAMERA if camera is None else camera
    return camera_px_per_unit(w, h, cam.pose, cam.fov)


def shown_camera(renderer, view) -> CameraState:
    """The camera of the scene output 1 shows on `renderer`
    (`graph.shown_camera`, in the graph it last built), in `view`'s store;
    the default camera with no renderer or none built yet."""
    return rgraph.shown_camera(getattr(renderer, "_graph", None), view)


class _DevicesMade(NamedTuple):
    """What `main`'s devices hook made beside the deck: the
    device registry, the dream, the style and the transfer worker (or None), the keep-awake and the
    segment workers' closer."""

    device_reg: devices.DeviceRegistry
    dream_io: object | None
    style_io: object | None
    transfer_io: object | None
    awake: object
    segmenters: object


@dataclass
class Stage:
    """The engine's own objects beside the decks, which the control surface
    reads and the frame draws with, whether or not a panel is drawn here:
    every render output's slot, the recorder, GRAPH's preview of the picture
    behind its nodes and of what is on air (`monitor`), the displays' rows, the
    playlist, where this Mac's NDI
    out choice is kept (None with ``--laptop``), the render window's overlay,
    why there is no dream worker, whether ``app.restart`` was asked for, and
    this Mac's panel key rows at launch as (key name, modifiers), which the
    table's key rows settle a chord with while no panel has said its own."""

    outputs: list = field(default_factory=list)
    recorder: Recorder | None = None
    preview: Preview | None = None
    monitor: Preview | None = None
    displays: Running | None = None
    playing: playlist.Playing | None = None
    publish_home: Path | None = None
    output: Output | None = None
    dream_error: str = ""
    restart_requested: bool = False
    nav_chords: list = field(default_factory=list)

    def restart(self) -> None:
        """``app.restart`` asked: the frame restarts the process at its end."""
        self.restart_requested = True


@dataclass
class Host:
    """Everything one frame touches, built once by `main()`; `frame()` runs a
    frame over it. Optional adapters are `None` when their config gate is
    shut. `draw_render` / `restart` / `quit` are the window
    system's three moves, closures in `main()` so the order can be tested
    over stubs (tests/host/test_windows_and_presenting.py)."""

    reg: Registry
    view: ViewState
    control: Control
    audio: AudioEngine
    router: Router
    clock: tempo.Clock
    lfos: lfo.LFOs
    keys: Keys
    mouse: Mouse
    output: Output
    renderer: Renderer
    stage: Stage
    reloader: HotReloader
    draw_render: Callable[[float], None]
    restart: Callable[[], None]
    quit: Callable[[], None]
    # whose commands the output windows' keys are (the mouse has its own way to it)
    hand: Hand = field(default_factory=lambda: Hand("window"))
    # the device registry (devices.py): the pad, MIDI, the
    # hands, the bridge — every input and output the config lists
    devices: devices.DeviceRegistry | None = None
    dream_io: object | None = None    # the look-back's worker: not a device
    style_io: object | None = None    # the Style effect's, likewise
    transfer_io: object | None = None # the Transfer effect's
    learn: object | None = None       # learn.Learn: what MIDI and the hands complete
    media: MediaIO | None = None      # the media folder and channels
    render_watch: RenderWatch | None = None   # the render window's health (watchdog.py)
    recorder: Recorder | None = None  # output 1 to a file (media/record.py): fed the sound
    undo: object | None = None        # undo.Undo of the panel's deck
    # every undo stack, each ticked once a frame: each deck's and
    # the meta controller's. Empty (a host from a test): `undo` alone
    stacks: tuple = ()
    # every opened render output's window settings, output 1's (`output`)
    # first; each applied once a frame
    outputs: list = field(default_factory=list)
    # the deck (deck.py): the bundle `reg`, `view`, `router`,
    # `lfos`, `renderer`, `learn` and `undo` above belong to
    deck: Deck | None = None
    # the decks off air: each runs its scene-setters, its pass
    # and its integrator in the frame; nothing else in the frame touches them
    off_air: list = field(default_factory=list)
    # the pointers `Host`'s handles read through (below); None (a
    # host from a test): the handles are what was assigned
    on_air_pointer: Pointer | None = None
    panel_pointer: Pointer | None = None
    keys_pointer: Pointer | None = None     # the keys' own: key rows and ↑/↓
    # the crossfader and the decks (deck.MetaController): `frame` ticks it first, so
    # every handle above reads the frame's deck on air from the frame's first line
    meta: MetaController | None = None
    # makes the render context current: what `frame` runs a hot reload's hooks in
    # None (a host from a test): whatever is current
    render_current: Callable[[], None] | None = None
    # the world objects (world.py): the shape and the hands, stepped
    # once a frame after the integrator (`_step_world`). None: no world step
    world: worlds.World | None = None
    # the GPU layer's frame accounting (`gpu.Gpu`): `frame` marks its stages
    # on it. None (a host from a test): nothing is marked
    gpu: gpu.Gpu | None = None

    @property
    def adapters(self) -> tuple:
        """What `close_all` closes, in shutdown order: the media channels
        and folder (their sources go before the devices that may
        feed them), the registry (every device, last listed first — the pad
        included), the dream worker, the style worker and the transfer worker."""
        return (getattr(self, "media", None), self.devices, self.dream_io, self.style_io, self.transfer_io)

    @property
    def pad(self):
        """The open `gamepad.Pad`, or None (the pad device runs the
        sticks' steering job itself)."""
        return self.devices.adapter("gamepad") if self.devices is not None else None


# `frame`'s flat handles read through the pointers. The outputs,
# the pass and the sinks' fallback are the deck on air's; Learn and the undo
# that is ticked are the panel's (every deck's undo is ticked). Set after the class,
# so the dataclass keeps them as required fields of its `__init__`
for _handle in ("reg", "view", "router", "lfos", "renderer"):
    setattr(Host, _handle, Through(_handle, via="on_air_pointer"))
Host.deck = Through(None, via="on_air_pointer")
Host.deck.name = "deck"
for _handle in ("learn", "undo"):
    setattr(Host, _handle, Through(_handle, via="panel_pointer"))


def _off_air(h: Host, what: str, step: Callable[[Deck], object]) -> str:
    """`step` on each deck off air, a raise costing the on-air
    deck nothing; what the first raised, "" when none did."""
    said = ""
    for d in h.off_air:
        try:
            step(d)
        except Exception as e:  # noqa: BLE001 — deck 2 must not cost the on-air deck
            said = said or _err(f"deck off air: {what}", e)
    return said


def _shape_ids(view) -> list[str]:
    """Every shape node in `view`'s store, by id in number order."""
    nodes = getattr(view, "nodes", {})
    out = [sid for sid, st in nodes.items()
           if worlds.kind_of(sid) == SHAPE_KIND and callable(getattr(st, "reroot", None))]
    return sorted(out, key=lambda sid: int(sid.rpartition(".")[2]))


def _space(h: Host, reg) -> None:
    """`_space_of` for every shape node of the on-air view, each against its
    own world object."""
    for sid in _shape_ids(h.view):
        _space_of(h, reg, sid)


def _space_of(h: Host, reg, sid: str) -> None:
    """Is the on-air view inside shape `sid`'s fractal? Outside, a grab
    holds the shape as an object (the world's offset); inside — the
    shape too big to keep whole in the hand rig's box, or the view gone into a cell
    (`fractal.wants_inside`) — it holds the space, whose placement and flight
    are the view's own. Crosses when that changes, redrawing nothing: the
    view takes the object's offset in (`fractal.go_inside`, `World.to_space`)
    or hands it back (`fractal.go_outside`, `World.to_object`). A view whose
    dive a load or Reset view set brings the world along with it. Before the
    re-root, so an object is never re-rooted."""
    view = h.view
    sh = shape_of(view, sid)
    shape = _shape_of(h.world, sid)
    dive = _dive_of(sh)
    if dive is not None and dive.shape is not None and dive.shape != int(sh.form):
        fractal.leave(sh)                # another shape: the dive starts over
    if dive is None or fractal.spec_of(sh.form) is None:
        if dive is not None and dive.inside:
            fractal.leave(sh)
        if shape is not None and not shape[1].bounded:
            shape[0].to_object(sid, np.eye(4), sh.pose)
        return
    box = poi.DEFAULT_BOX
    if shape is not None and shape[0].box is not None:
        box = shape[0].box
    if dive.inside:
        # a frame that crosses out takes the zoom and turn since the last step
        # about the middle first (`fractal.centre`: the wheel left
        # that pivot to it, and the crossing would skip it). Only then: a frame
        # that stays inside takes them once, with the dive rate's, in the step
        # The one verdict, on the centred pose, decides the crossing below too
        off_d = _drawn_off(h, view, sid)
        out = _crosses_out(view, box, off_d, sid)
        if out:
            fractal.centre(sh, reg, off_d,
                           eye=shown_camera(getattr(h, "renderer", None), view), sid=sid)
        if shape is not None and shape[1].bounded:        # a load handed a dive in:
            shape[0].to_space(sid, sh.pose)                    # a new look, still
            b = shape[0].bodies.get(sid)
            if b is not None:
                b.still()
        if out:
            off = fractal.go_outside(sh, reg, sid)
            if shape is not None:
                shape[0].to_object(sid, off, sh.pose)
        return
    if shape is not None and not shape[1].bounded:        # Reset view: the space comes home
        shape[0].to_object(sid, np.eye(4), sh.pose)
    off = shapeframe.drawn_offset(sh, h.world, sid)
    if fractal.wants_inside(sh, box, off):
        home = sh.pose                    # as drawn, before the view takes it in
        fractal.go_inside(sh, reg, off, sid)
        if shape is not None:
            shape[0].to_space(sid, home)


def _crosses_out(view, box, off, sid: str) -> bool:
    """Would this frame's view, its zoom and turn taken about the middle
    (`fractal.centre`), leave the inside of shape `sid`'s fractal
    (`wants_inside`)? Previewed on the shape and put back as it was, moving
    nothing."""
    sh = shape_of(view, sid)
    d = sh.dive
    held = (sh.pose, sh.turned, d.seen, d.settled,
            np.array(getattr(d, "frame", np.zeros(4)), dtype=np.float64))
    try:
        fractal.centre(sh, None, off, eye=view)
        return not fractal.wants_inside(sh, box, shapeframe.drawn_offset(sh))
    finally:
        sh.pose, sh.turned = held[0], held[1]
        d.seen, d.settled, d.frame = held[2:]


def _dive_of(shape):
    """The shape's dive (`fractal.Dive`), by its fields, not its class: a hot
    reload of fractal.py leaves the live one an older class. None for a shape
    with none (or a stand-in)."""
    d = getattr(shape, "dive", None)
    return d if isinstance(getattr(d, "path", None), list) and hasattr(d, "inside") else None


def _shape_of(world, sid: str) -> tuple[worlds.World, worlds.WorldObject] | None:
    """The world and shape `sid`'s object; None with no world (or a stand-in)."""
    if not isinstance(world, worlds.World):
        return None
    obj = world.objects.get(sid)
    return (world, obj) if obj is not None else None


def _reroot(h: Host, reg, dt: float = 0.0) -> None:
    """Each of the on-air view's shapes re-rooted (`ShapeState.reroot`,
    `fractal.step`), told the offset drawn after it (`shapeframe.drawn_offset`)
    so the cell it takes is the one under the eye, seen through the camera of
    the scene output 1 shows (`shown_camera`). Decks off air re-root with none."""
    view = h.view
    eye = shown_camera(getattr(h, "renderer", None), view)
    for sid in _shape_ids(view):
        shape_of(view, sid).reroot(reg, _drawn_off(h, view, sid), dt, eye, sid=sid)


def _drawn_off(h: Host, view, sid: str):
    """The offset drawn after shape `sid` (`shapeframe.drawn_offset`), for the
    dive's middle of the screen; None for a shape with no dive or no offset."""
    sh = shape_of(view, sid)
    if _dive_of(sh) is None:
        return None
    return shapeframe.drawn_offset(sh, h.world, sid)


def _reroot_off_air(d, dt: float = 0.0) -> None:
    """A deck off air re-rooted, each shape: no world of its own, but the room
    placement its dive carries (`Dive.shift`, a loaded dive's) is drawn all
    the same (`shapeframe.drawn_offset`), so the dive centres where it is drawn."""
    view = d.view
    for sid in _shape_ids(view):
        sh = shape_of(view, sid)
        off = shapeframe.drawn_offset(sh) if _dive_of(sh) is not None else None
        sh.reroot(d.reg, off, dt, view, sid=sid)


def _fly(h: Host, reg) -> None:
    """Inside a fractal, what the grip and its physics did to the space this
    frame (each shape object's offset, world units) folded into the view
    (`fractal.fold_flight`): it turns about the middle of the screen and moves
    through the fractal's own space. After the world's step."""
    for sid in _shape_ids(h.view):
        sh = shape_of(h.view, sid)
        shape, dive = _shape_of(h.world, sid), _dive_of(sh)
        if shape is None or shape[1].bounded or dive is None or not dive.inside:
            continue
        fractal.fold_flight(sh, reg, shape[1].offset.model3(), shape[1].epoch, sid)


def _fit_sandboxes(h: Host) -> None:
    """Each flying camera's sandbox goal (`CameraState.aim_sandbox`): the
    sphere round what the scenes wired to it draw (`sandbox.fit`, the point
    clouds' frames from the renderer's source), in the graph the renderer
    last built. A fit that finds nothing to bound, or no
    graph built yet, leaves the goal where it was."""
    # DEBT: flight-sandbox-on-air-only
    flying = [sid for sid, st in h.view.nodes.items()
              if isinstance(st, CameraState) and st.flight is not None]
    graph = getattr(h.renderer, "_graph", None) if flying else None
    if graph is None:
        return
    clouds = getattr(h.renderer, "cloud_source", None)      # cloud:<role> → its frame
    for sid in flying:
        got = sandbox.fit(graph, h.view, h.world, sid, clouds=clouds)
        if got is not None:
            h.view.nodes[sid].aim_sandbox(got)


def on_air_crops(h) -> dict:
    """The crop quads of the on-air deck's patch, by the device they crop
    (`graph.cloud_crops` of its graph section); a patch on a deck off air
    crops nothing. No deck or no graph: {}."""
    deck = getattr(h, "deck", None)
    gs = getattr(getattr(deck, "loaded_patch", None), "graph", None)
    return rgraph.cloud_crops(getattr(gs, "spec", None))


def frame(h: Host, now: float, dt: float) -> bool:
    """One frame, in the order ARCHITECTURE §2 states: the scene-setters
    (keys, loop keys, the devices polled — pad, MIDI — the macros' base
    subscribers) write bases, and the undo watcher compares them
    (`undo.tick`); the sources feed the table (output, mouse,
    audio, the devices' feeds — hands, bridge); the pass lands offsets in
    dependency order, the LFOs stepping inside it (`router.modulate`),
    then `reg.apply`; the sinks send (`devices.send`), `integrate`; then the render windows draw. Returns False
    when a guarded block raised — the error is on `reloader.runtime_error`
    and the loop goes on, so the next save can fix it.

    A deck off air (`Host.off_air`) sets its macros'
    bases beside the on-air deck's and runs its pass and apply straight
    **after** the on-air deck's, so what it reads of a shared meta param (a
    route's scale on `master.gain`) is this frame's, landed by the on-air
    deck, the meta controller's lead; then its integrator.

    The crossfader comes first of all (`MetaController.tick`), so the
    deck arriving on air is the one this frame's `dim`, `bands` and `max_frame` go
    to, and `reg` and `router` here are that deck's."""
    ok = True
    if h.meta is not None:
        try:
            h.meta.tick(now, dt)
        except Exception as e:  # noqa: BLE001
            ok, h.reloader.runtime_error = False, _err("crossfader", e)
    reg, keys, router, reloader = h.reg, h.keys, h.router, h.reloader
    # the router's shared half (routing_sources.Sources): where
    # the audio lanes' names and the devices' feeds go — the router's own,
    # so the pad's lanes (fed through the router in `devs.poll`) and every
    # other feed land in one place
    sources = router.sources
    # the keys' own deck: their rows and ↑/↓
    on_keys = h.keys_pointer.deck if h.keys_pointer is not None else h
    h.clock.tick(now)   # the clock's "now" for the frame: a trigger and the LFO step agree

    # the render context current for a reload's `on_reload` hooks: they build the
    # renderer's vertex arrays and framebuffers, which no other context can use
    # Every frame, as the poll cannot say beforehand whether a reload is due.
    if h.render_current is not None:
        h.render_current()
    reloader.poll()     # its own throttle clock (monotonic): a file watch, not a frame clock

    # ---- polled keys, from the render windows and every panel session ----
    # what each panel said of its window since the last frame lands first, ahead of every key read (`Keys.begin`)
    begin = getattr(keys, "begin", None)
    if begin is not None:
        begin()
    # No bare letter quits, Esc included: they are all too easy to hit
    # mid-show, and every letter is a key a row can be learned onto. The
    # window's close button and Ctrl+C ask the loop to quit; ⌘Q is the
    # window manager's, and does not come through here.
    shift = keys.shift()
    # Cmd+R restarts; it claims R's edge first, so the table's `key:R`
    # (shape.1.reset) never hears it — a press with ⌘ held is the loop's
    if keys.super() and keys.pressed(glfw.KEY_R):
        h.restart()
    # a panel's ⌘ chords are claimed likewise, so brightness (the table's
    # bare [ ]) never hears ⌘[ / ⌘] pressed in a render window; the panel
    # that acts on them claims them in its own window (`ui_keys.claim`)
    if keys.super():
        for key in panel_keys.PANEL_CHORDS:
            keys.pressed(key)
    # the table's key rows (B / ⇧B, R, F1–F8 / ⇧F1–F8, and the rest), a chord
    # settled with the panels' own rows (H, the number row, - and =, ⌘K), which
    # a panel fires itself: what each panel says with its keys, and while none
    # has said any, this Mac's as read at launch. So ⌘K in a render window is
    # never the bare K row, with no panel attached too, and a row a panel
    # started since no longer holds stops nothing
    api = getattr(getattr(h.devices, "clients", None), "surface", None)
    watch = action_log.watcher(api) if api is not None else None
    hand = h.hand.on(h.keys_pointer.deck if h.keys_pointer is not None else Bare(on_keys.reg, on_keys.router.table))
    with watch("key", "keys", on_keys.router) if watch is not None else nullcontext():
        on_keys.router.keys(keys, beside=getattr(keys, "panel_chords", ()) or h.stage.nav_chords, hand=hand)
    # ↑/↓ ride depth4 toward its range limit, accelerating with hold
    for key, sgn in ((glfw.KEY_UP, 1.0), (glfw.KEY_DOWN, -1.0)):
        hold = keys.held(key, now)
        if hold > 0.0:
            ramp = min(hold / D4_RAMP, 1.0)
            rate = D4_RATE0 + (D4_RATE1 - D4_RATE0) * ramp * ramp
            with watch("key", "keys", on_keys.router) if watch is not None else nullcontext():
                p = on_keys.reg["shape.1.depth4"]
                hand.nudge((p, gamepad.depth_ride(p, sgn * rate * dt)))

    # ---- the devices, polled (devices.py): the pad (a second
    # hand on the same controls — imgui never claims it, so it works even
    # while the panel has keyboard focus; a press that completes an armed
    # learn does not also fire its old row) delivers its rows, then runs
    # the sticks' default steering job (gamepad.steer: each axis
    # no route names, a relative move on the base); each MIDI desk applies
    # its rows; the hands and the bridge feed below. A device that raises
    # records itself on the registry; the frame goes on and `ok` keeps the
    # note alive until a clean frame ----
    _mark(h, "input")
    devs = h.devices
    if devs is not None:
        devs.poll(dt, now, router=router, learn=h.learn, watch=watch)
        if devs.error:
            ok, reloader.runtime_error = False, devs.error
        devs.crop(on_air_crops(h))      # the sensors cut what the on-air patch's crop quads hide
    _mark(h, "setters")

    # ---- the media channels: each follows its slot — a source
    # opened or closed, never decoded here — and a clip's transport steps
    # on the bases the devices just wrote ----
    media = getattr(h, "media", None)
    if media is not None:
        try:
            media.poll(dt, now)
        except Exception as e:  # noqa: BLE001
            ok, reloader.runtime_error = False, _err("media", e)

    # ---- the macros' base subscribers: the last scene-setter — a macro
    # whose base moved (a knob just now, the panel last frame, a restore)
    # sets its subscribers' bases before any source feeds ----
    try:
        router.follow_macros()
    except Exception as e:  # noqa: BLE001
        ok, reloader.runtime_error = False, _err("macros", e)
    if said := _off_air(h, "macros", lambda d: d.router.follow_macros()):
        ok, reloader.runtime_error = False, said

    # ---- undo: every scene-setter of this frame has written its base
    # (the panel's edits are last frame's tail), so compare the bases and
    # the loadable patch's table against last frame's — a change opens a step, a
    # settle time closes it. No performer has run yet; a performer writes a
    # base only on a step it holds open (undo.py) ----
    for stack in h.stacks or (h.undo,):
        if stack is None:
            continue
        try:
            stack.tick(now)
        except Exception as e:  # noqa: BLE001
            ok, reloader.runtime_error = False, _err("undo", e)

    # ---- output: the render window follows the output.* params; a later
    # render output follows its config entry ----
    h.output.apply()
    for out in h.outputs:
        if out is not h.output:
            out.apply()
    h.renderer.bg_alpha = h.output.bg_alpha
    # the master dim, the frame's last pass; getattr: an
    # Output made before a hot reload brought the attribute has none
    h.renderer.dim = getattr(h.output, "dim", 1.0)
    # the render cap (output.render): the frame's size, whatever the screens
    h.renderer.max_frame = getattr(h.output, "max_frame", None)

    # ---- mouse: turn / pan / zoom, render window only ----
    h.mouse.poll(shift)

    # ---- audio + rotation + draw, guarded: hot-reloaded code may raise;
    # record it and keep the loop alive so the next save can fix it ----
    try:
        audio = h.audio
        audio.step(dt)
        audio.publish(sources)      # every analyzer's lanes and their names, like every source
        h.clock.publish(sources)    # the clock's, a pulse a beat and one a bar
        if h.recorder is not None:
            h.recorder.hear(audio)  # this frame's samples of the recording's sound
        if devs is not None:
            # the devices' feeds: the hands feed `hand` (and complete a
            # hand Learn), the bridge feeds `ext` (its out half is a sink,
            # below) — each guarded by the registry, the first error the banner's
            devs.feed(sources)
            if devs.error and ok:
                ok, reloader.runtime_error = False, devs.error
        # the lanes are a modulation source like any other (routing.py);
        # once every source has spoken for this frame, the pass runs the
        # patch in dependency order — the LFOs step inside it, on the
        # frame's clock, each after the knobs it reads — and
        # `reg.apply` lands base + offsets on the rest before the
        # integrator reads them
        router.modulate(dt, now)   # dt: the rows' motion; now: the LFOs'
        reg.apply()

        def off_air_pass(d: Deck) -> None:
            d.router.modulate(dt, now)
            d.reg.apply()
        if said := _off_air(h, "pass", off_air_pass):
            ok, reloader.runtime_error = False, said
        if devs is not None:        # the sinks read effective values out
            devs.send(reg, audio)   # every analyzer's lanes
            if devs.error and ok:
                ok, reloader.runtime_error = False, devs.error
    except Exception as e:  # noqa: BLE001
        ok, reloader.runtime_error = False, _err("step", e)
    # each flying camera's sandbox goal from what its scenes draw, before
    # the integrator flies it
    try:
        _fit_sandboxes(h)
    except Exception as e:  # noqa: BLE001
        ok, reloader.runtime_error = False, _err("camera.sandbox", e)
    # the integrator on its own: the turn, the field's motion
    # and the media path keep moving through a step that raised every frame
    try:
        h.view.integrate(dt)
    except Exception as e:  # noqa: BLE001
        ok, reloader.runtime_error = False, _err("view.integrate", e)
    if said := _off_air(h, "integrate", lambda d: d.view.integrate(dt)):
        ok, reloader.runtime_error = False, said
    # a self-similar shape's view, re-rooted once the zoom has gone a level
    # in or out (fractal.py): the same picture at a zoom that never runs out
    try:
        _space(h, reg)
        _reroot(h, reg, dt)
    except Exception as e:  # noqa: BLE001
        ok, reloader.runtime_error = False, _err("shape.reroot", e)
    if said := _off_air(h, "reroot", lambda d: _reroot_off_air(d, dt)):
        ok, reloader.runtime_error = False, said
    # the world: the shape's home from this frame's params, the
    # puppets (the palms, read after HandsIO.poll), then the physics' fixed
    # steps; the render below reads the poses
    try:
        _step_world(h, dt)
        _fly(h, reg)
    except Exception as e:  # noqa: BLE001
        ok, reloader.runtime_error = False, _err("world", e)
    # the lanes of the analyzer a desk controls as a route reads them (out /
    # CEIL), for the patterns that draw the bands themselves (u_levels): render
    # input, read-only, like the dim — never a param
    h.renderer.bands = _bands(h.audio)
    watch = h.render_watch
    if watch is not None:     # a NaN / inf a param dropped: named once in the stall log
        watch.nonfinite(getattr(reg, "nonfinite", ()))

    # ---- the render windows. A raising draw leaves them on their last
    # frame — the render watch logs it (traceback, once per error) and a
    # panel's red banner names it, until dismissed ----
    _mark(h, "pass")
    try:
        h.draw_render(dt)
    except Exception as e:  # noqa: BLE001
        ok, reloader.runtime_error = False, _err("render.draw", e)
        if watch is not None:
            watch.failed(e, now)
    else:
        if watch is not None:
            watch.drew(now)
    _mark(h, "render")
    if ok:
        reloader.runtime_error = ""
    if watch is not None:     # no presented render frame for 2 s: logged, bannered
        watch.tick(now)

    if h.stage.restart_requested:
        h.stage.restart_requested = False
        h.restart()
    return ok


def _mark(h: Host, stage: str) -> None:
    """The frame's stage `stage` ends now, on the host's GPU layer if it has one."""
    g = getattr(h, "gpu", None)
    if g is not None:
        g.mark(stage)


def palm_in_world(skel: dict, cal: np.ndarray):
    """A `hands.core.skeleton`'s palm in the world (the hand objects'
    puppets): (position (3), rotation 3×3), through `cal` (Leap mm → world,
    `ghost.leap_to_world` of the calibration) — the transform the ghost hand is drawn
    through, so the position is where its palm is drawn. The rotation's columns
    are `hands.room.palm_axes` (right, up, back) of the palm through the
    calibration's turn: a proper rotation, mirror or not. None for a palm that
    gives no frame. Here, not in ghost.py: `hands` is the meta controller's,
    and the render stack does not reach it (tests/contracts/test_walls.py)."""
    from .hands.room import palm_axes  # lazily: importing app imports no hands adapter

    p = cal @ np.array([*map(float, skel["palm"]), 1.0])
    t = (cal[:3, :3] / max(float(np.linalg.norm(cal[:3, 0])), 1e-12)).tolist()   # s · R, s off
    turn = ((t[0][0], t[0][1], t[0][2]), (t[1][0], t[1][1], t[1][2]), (t[2][0], t[2][1], t[2][2]))
    axes = palm_axes(skel["normal"], skel["direction"], turn)
    if axes is None or not np.isfinite(p).all():
        return None
    return p[:3].copy(), np.array(axes, dtype=np.float64).T


def palms_in_world(src, mirror: bool = False) -> dict:
    """side → `palm_in_world` for the hands tracker `src` (anything with
    ``.skeleton``, `Renderer.hands_tracker`) has this frame, through the
    calibration every hands node is placed by (`ghost.calibration`: the
    tracking mode, the room's `mirror` — `hands.mirror` —, the box and
    the Leap calibration's units) — whether or not any hands node is shown. A side
    not seen is missing; no tracker, {}."""
    skel = (getattr(src, "skeleton", None) or {}) if src is not None else {}
    if not skel:
        return {}
    m, fit = ghosts.fitted(src, bool(mirror))
    cal = ghosts.leap_to_world(fit, m)
    return {side: palm_in_world(sk, cal) for side, sk in skel.items()}


PLACED_KINDS = ("shape", "cloud", "camera")   # placed at their state's own `pose`
HANDS_KIND = "hands"                         # placed at the tracker's calibration
# a node id itself, `<kind>.<n>`: never a setting stored beneath one (`hands.1.guide`)
PLACED_ID = re.compile(rf"(?:{'|'.join((*PLACED_KINDS, HANDS_KIND))})\.[1-9][0-9]*")


def placements(view, src=None, mirror: bool = False) -> dict:
    """Node id → its pose, for every node of `view`'s store placed in the
    world (`world.World.sync`): each geometry node and camera, its id a node id
    (`PLACED_ID`: never a setting stored beneath one), chosen by the
    kind its id names (`world.kind_of`), never by its state's class, so a
    state a hot reload has or has not re-classed is placed alike. A shape's,
    a point cloud's and a camera's pose is its state's `pose`, a hands
    node's the calibration of the hands tracker `src` (`ghost.calibration`,
    through the tracking mode and the room's `mirror`; the identity with no
    tracker)."""
    hands = None
    out: dict = {}
    for nid, st in getattr(view, "nodes", {}).items():
        if not PLACED_ID.fullmatch(nid):
            continue
        kind = worlds.kind_of(nid)
        if kind in PLACED_KINDS:
            pose = getattr(st, "pose", None)
            if pose is not None:
                out[nid] = pose
        elif kind == HANDS_KIND:
            if hands is None:
                hands = worlds.Pose()
                if src is not None:
                    hands = ghosts.fitted(src, bool(mirror))[1]
            out[nid] = hands
    return out


def _step_world(h: Host, dt: float) -> None:
    """The world's frame (ARCHITECTURE §2 step 13a): every geometry node and
    camera of the on-air deck placed at its node's pose as it landed this
    frame (`placements`, `World.sync`; inside a fractal the shape is the
    space, its home the identity), the palms' puppets read through the
    ghost hands' calibration (`palms_in_world`), then the physics steps."""
    world = h.world
    if world is None:
        return
    get = getattr(getattr(h, "reg", None), "get", None)
    mirror = get(hands_room.MIRROR) if callable(get) else None
    mirrored = bool(getattr(mirror, "value", False))
    # (the room's one hands tracker: its palms are the world's puppets)
    trackers = getattr(h.renderer, "hands_devices", None)
    src = trackers.hands_tracker() if trackers is not None else None
    world.sync(placements(h.view, src, mirrored))
    # the on-air deck's grip (a patch's own, `reg.grip`) sets the shape's
    # body, joint and clutches; a deck switch hands the one world to the other's
    state = getattr(getattr(h, "reg", None), "grip", None)
    if not isinstance(getattr(state, "on", None), bool):     # no grip on this registry
        state = None
    if state is not None:
        router = h.router
        grip.apply(world, state, lambda address: grip.lane_closed(router, address))
    world.frame(dt, palms_in_world(src, mirrored))
    if state is not None:
        grip.publish(getattr(h, "router", None), world, state)   # `grip:*`, the next frame's


def _args(argv: list[str] | None = None) -> argparse.Namespace:
    """The command line. ``--laptop`` (or ``--single``): no projector on
    this machine — config.laptop reads the performance Mac's config for one screen."""
    p = argparse.ArgumentParser(prog="hyperspace", description="Real-time 4D polytope visualizer.",
                                epilog=("hyperspace engine | load | set | record | publish | panel: this "
                                        "user's engine from the command line (`hyperspace engine -h`)"))
    p.add_argument("--laptop", "--single", action="store_true",
                   help="one screen, no projector: the render output is a plain window "
                        "(no fullscreen, no overlay, no later outputs) and the controls "
                        "come to the front; this Mac's remembered window spots are "
                        "neither used nor overwritten")
    p.add_argument("--engine", action="store_true",
                   help="run as this user's engine (`hyperspace engine start` launches it): one "
                        "at a time, its control server on in the engine's folder whatever the "
                        "device list says, and stopped by `hyperspace engine stop`; implied by "
                        "--panel process, the default")
    p.add_argument("--no-window", action="store_true",
                   help="with --engine: no window is shown, neither the controls nor an output; "
                        "output 1 is drawn all the same, for a recording or a publisher")
    panelwatch.flags(p)
    args = p.parse_args(argv)
    # --no-window shows no window, so with no --panel it starts no panel either
    args.panel = args.panel or (panelwatch.NONE if args.no_window else panelwatch.DEFAULT_MODE)
    # a panel process finds its engine by the engine's folder and says hello with
    # its owner token: a launch that supervises one is this user's engine
    args.engine = args.engine or args.panel == panelwatch.PROCESS
    if args.no_window and not args.engine:
        p.error("--no-window runs the engine: give --engine too")
    return args


def library_root(cfg: dict, home: Path) -> tuple[Path, bool]:
    """(the library, whether this launch knows none): the config's library path; with
    none, the home, unknown when the config did not read (the home is then no stand-in,
    as what is written there is lost on the next good launch)."""
    lp = cfg.get("library", {}).get("path", "")
    return (Path(lp), False) if lp else (home, bool(cfg.get("error")))


def _meta_devices(library: Any) -> list[dict]:
    """The meta controller's own devices as entries; none before it is built."""
    state = getattr(library, "meta_state", None)
    return state.device_entries() if state is not None else []


def main(argv: list[str] | None = None) -> None:
    args = _args(argv)                    # before GLFW: --help prints and exits here
    # the engine's lock, before anything opens: a second engine says so and goes
    held = daemon.hold() if args.engine else None
    if isinstance(held, str):
        raise SystemExit(held)
    windowless = args.no_window
    # where the panel is drawn (`panelwatch.MODES`): a process of its own, or nowhere
    panel_mode = args.panel
    # before GLFW too: a Ctrl-C during the seconds of startup below is a quit,
    # not a traceback out of half-built windows. SIGTERM is the kernel's, and
    # stays the kernel's: see `_install_quit_signals`
    quitting = _install_quit_signals()
    fronting = Front().install() if panel_mode == panelwatch.PROCESS else Front()
    glfw.init_hint(glfw.COCOA_CHDIR_RESOURCES, False)   # in a bundle, paths stay the caller's
    if not glfw.init():
        raise SystemExit(daemon.no_display("GLFW failed to initialise") if args.engine
                         else "GLFW failed to initialise")
    glfwreads.hold(glfw)
    cfg = config.load()                   # before the windows: output.overlay is a creation hint
    if args.laptop:
        config.laptop(cfg)
    home = library_home()                 # the folder config.load has just ensured
    # the stall log (watchdog.py), <home>/stall.log, open and kill -USR1 heard from
    # here on, before the control server says the engine is up; stalls looked for from `start`
    loaded: list[Callable[[], str | None]] = [lambda: None]   # what names the loaded patch, once there is one
    watchdog = Watchdog(home / LOG_NAME, loadable=lambda: loaded[0]()).listen()
    media_live.prewarm()                  # video's and NDI's libraries, in a child: off this GIL
    # what is plugged in is listed (`detected.py`), beside the meta controller's own devices
    hub = sources.Hub()                     # the programs that read hardware, once they are there
    scans = {"pads": detected.pad_scan(hub), "kinects": detected.kinect_scan(hub), "hands": detected.hands_scan(hub),
             "midi": detected.midi_scan(hub, lambda: detected.sink_ports(_meta_devices(library)))}
    # the app's own: the engine's control server on, with an owner token, for this run
    # (the engine's owner token is also what its panel process says hello with)
    own = tuple((*o[:2], daemon.control()) if args.engine and o[1] == "control" else o for o in detected.OWN)
    device_set = detected.DeviceSet(detected.Detector(home, scans=scans),
                                    analyzers=lambda: library.meta_state.analyzers, own=own,
                                    outputs=lambda: library.meta_state.device_entries())
    # which display shows what, likewise. --laptop leaves the rows alone: not read,
    # not written, not seeded (config.laptop's one plain window, as ever)
    # --no-window opens no window to see, so no row is read either: no output has a display
    display_list = (None if args.laptop or windowless else
                    DisplayList.open(cfg, home, placement.screens(glfw), (RENDER_SIZE, CONTROL_SIZE)))
    want = (Wanted() if windowless else
            None if display_list is None else wanted(display_list.current, placement.screens(glfw)))
    # each display's surface (its masks and pin), kept beside the rows; --laptop reads none
    surface_list = None if args.laptop or windowless else SurfaceList.open(cfg, home)
    # the players, on this Mac: the store's meta.players, before the devices
    # read who holds what
    players = Players.load(home, cfg.setdefault("notes", []))
    # the window that holds the render context, hidden, which no unplug can take
    try:
        root_win = _root_window()
    except SystemExit as e:
        raise SystemExit(daemon.no_display(str(e)) if args.engine else e.code) from None
    # the render outputs (one per output.screens entry, one
    # with none); output 1's window is the render window.
    # On a laptop the kept places are not read: they are the performance Mac's;
    # with no window shown, none is read either
    # DEBT: engine-needs-window-server
    slots, _ = _windows(_overlay_allowed(cfg), cfg,
                        None if args.laptop or windowless else home, root_win, want,
                        control=False)
    render_win = slots[0].win                 # None when no display shows output 1

    # the render side: moderngl on the root's context — it renders every
    # output's frame; the first live output's window paces the loop
    # (`pacing.Pacer`)
    glfw.make_context_current(root_win)
    glfw.swap_interval(0)
    ctx = moderngl.create_context()
    renderer = Renderer(ctx)
    # the world objects: one world, the renderers' (deck 2's is a sibling)
    world = worlds.World.default()
    renderer.world = world
    root = Root(root_win, Offscreen(ctx), Pacer(glfw), logical=RENDER_SIZE, size=RENDER_SIZE)
    # each output: a presenter on its own context, none waiting yet
    _open_presenters(slots, root_win, notes=cfg.setdefault("notes", []))
    root.pacer.choose(_slot_windows(slots), root_win)
    # the outputs published out, the root's context current; this Mac's
    # NDI choice from the panel (the store's `publish` namespace) over the output namespace's
    if not args.laptop:
        publish.apply_here(slots, publish.load_here(home))
        publish.apply_syphon(slots, publish.load_syphon(home))
    syphon_out = publish.syphon_maker(hub)
    _open_publishers(slots, ctx, cfg.setdefault("notes", []), syphon_out)

    audio = AudioEngine(inputs=Inputs(hub))
    control = Control(audio)
    # loadable patches and the patches: in the home, or in
    # the folder the library path names — the machine files
    # (bindings, the machine store, logs) stay in the home either way
    # A config that doesn't read says nothing of the library: not the home either, whose
    # saves the next good launch would lose
    lib_root, unknown = library_root(cfg, home)
    # No library path is no library: the home is never one, so nothing
    # lists and every save is refused in words until machine.json names the Drive folder
    library = (Library(home / CONFIG_UNREAD, machine=home) if unknown
               else Library(home / NO_LIBRARY, machine=home) if lib_root == home
               else Library(lib_root, machine=home))
    # the media folder and the channels: the channels'
    # params are declared over this one `MediaState`, the loadable patch's bins are
    # its, and the renderer reads its frames
    media = _open_media(str(lib_root) if lib_root != home and not unknown else "", home)
    renderer.media = media.state
    control.library = library

    # the deck (deck.py): the registry, the view state, the
    # table, the router, the banks, the loadable patches, learn and undo,
    # built by `Deck.build`. The meta controller
    # objects built between its lines — the hands' setup, the outputs, the
    # panel, the devices — are the hooks below, each run at its place
    made = DeckHooksMade()          # what each hook below returned, filled by Deck.build
    mix = Mix()               # output.xfade and its seconds
    canvas = CanvasState()          # output.canvas.*: the picture behind GRAPH's nodes
    # record.on and the head's Record block: output 1 to a file (media/record.py)
    # made in the home, moved into the folder (the library's with none named) once whole
    shared_lib = lib_root if lib_root != home and not unknown else None
    recorder = Recorder(ctx, record_folder(cfg, home, shared_lib), None if args.laptop else home,
                        make_tap=Offscreen, say=library.say, work=home / MADE_IN,
                        hear_input=audio.inputs.open_named)
    recorder.notes = cfg.setdefault("notes", [])
    rendering = [renderer]    # the renderers whose segment workers an exit closes

    def hands_setup(reg: Registry):
        return _hand_settings(reg, home)        # before attach: "default" includes them

    stage = Stage(outputs=slots, recorder=recorder, publish_home=None if args.laptop else home)
    plug: Hotplug | None = None         # displays coming and going; made once the rows are

    def outputs_setup(reg: Registry) -> Output:
        # the render window's placement registers before attach, so "default"
        # includes output.* and reset / the dirty dot see them
        output = _make_output(render_win, reg, cfg)
        register_xfade(reg, mix)               # the deck fade: meta controls
        register_canvas(reg, canvas)
        record.register(reg, recorder)
        slots[0].output = output
        for sl in slots[1:]:                   # no params: the config says
            if sl.opened:
                sl.output = _later_output(sl)
        for sl in slots:                       # a further display's: likewise
            for also in sl.also:
                also.output = _also_output(also)
        # each opened output's switches: meta settings, seeded
        # from the config's launch values already on the slots, never saved
        register_switches(reg, slots)
        return output

    def load_table(reg: Registry) -> Bindings:
        # one binding table for keys, pad, MIDI and lanes — read before
        # attach for the same reason: the desk's shared meta param,
        # `desk.slew`, is the table's, at the app's default until the meta
        # controller's values say otherwise
        return _desk_table(reg, Bindings.load(bindings_path(home)))

    def experiments_setup(reg: Registry, s: ViewState, *, output) -> None:
        # the Joy-Con totem: off unless `totem.on`
        # says so or the pad window's word is clicked; never saved, so it may
        # register after attach (a fresh extra, library.py); `s` for the reset
        totem.register(reg, totem.TotemState())
        if totem.configured_on(cfg):
            reg["totem.on"].set(True)
        # the Joy-Con as a poi's handle: likewise; its
        # dials start from `poi` (weight, length, spring, gravity, drag,
        # hand, depth), the only way they outlast a launch
        poi_cfg = poi.configured(cfg)
        swing = poi.PoiState()
        poi.register(reg, swing, poi_cfg)
        renderer.poi_source = swing          # its guide over the outputs (poi_guide.py)
        if poi_cfg.get("on") is True:
            reg["poi.on"].set(True)
        # after attach, before the router; `output` is what the outputs hook returned
        if output is None:
            raise RuntimeError("Deck.build: the experiments hook needs the outputs hook's Output")
        stage.output = output
        if display_list is not None:           # a row per display
            stage.displays = Running(display_list, lambda: placement.screens(glfw), slots,
                                     opened_of(slots, want.control if want is not None else None),
                                     surfaces=surface_list)
        stage.preview = Preview(ctx)           # the picture behind the GRAPH page's nodes
        stage.monitor = Preview(ctx)           # on the deck off air, what is on air's inset there

    def devices_setup(reg: Registry, router: Router, learn: Learn, *,
                      hand_settings) -> _DevicesMade:
        # `hand_settings` is what the hands hook returned
        # the devices (devices.py): what is detected, the app's own and the
        # meta controller's, each opened behind its device entry, polled by
        # `frame` through the registry. The ghost renderer (the tracker's
        # skeletons) is pointed at it now and again whenever the entries
        # change; a control client's `quit` closes the root window, the door
        # it leaves by
        device_reg = _open_devices(cfg, devices.Context(reg=reg, table=router.table, learn=learn,
                                                 audio=audio, hand_settings=hand_settings,
                                                 notes=cfg.setdefault("notes", []), home=home,
                                                 players=players, sources=hub,
                                                 quit=lambda: glfw.set_window_should_close(root_win, True)),
                            device_set)

        def point_at_devices() -> None:
            for r in rendering:                      # either deck can be on air
                r.hands_devices = device_reg         # each hands node's tracker, by role
            router.follow_devices()                  # the MIDI roles and row schemes, again
        # schemes from the registry: the router asks it which
        # sources are lanes and in what order the pages offer them, the learn
        # what can be armed — each handed the registry, importing nothing
        router.use(device_reg)
        learn.devices = device_reg
        device_reg.listeners.append(point_at_devices)
        # a device coming or going, said on the status line with what it brings
        device_reg.said = lambda role, was, now: library.say(
            devices.arrival(device_reg.table_of(role, router.table), device_reg, role, was, now) or None)
        point_at_devices()
        renderer.hands_router = router           # the guide lights what the table routes
        renderer.cloud_source = device_reg              # cloud:<role> → the scene's point clouds
        # (the bus cuts: the renderer reads the loadable patches, `Deck.build`)
        media.state.resolver.devices = device_reg       # ndi: / syphon: / camera: ids → live feeds
        dream_io, stage.dream_error = _open_dream(cfg)
        if dream_io is not None:            # what the dream effect dreams with
            renderer.fx.dream_source = dream_io
        renderer.fx.style_source = style_io = _open_style(cfg)
        renderer.fx.transfer_source = transfer_io = _open_transfer(cfg)
        renderer.segment_cfg = cfg.get("segment", {})   # the segment workers' backend
        # …closed with the adapters, at quit and restart — deck 2's too
        segmenters = _Closer(lambda: _close_each([r.close for r in rendering]))
        awake = _open_awake(cfg)               # no screensaver over the show
        return _DevicesMade(device_reg, dream_io, style_io, transfer_io, awake, segmenters)

    # the meta controller's params, with what any deck's registry reads as it is built
    meta_reg = build_meta(control, audio, stage.restart, media=media.state)
    worlds.register(meta_reg, world)          # `world.reset`: one world, every deck
    meta_reg.dial_launch = dict(gamepad.DIAL_DEFAULT)
    deck = Deck.build(library=library, control=control, audio=audio, table=load_table,
                      renderer=renderer, media=media.state, restart=stage.restart, meta_reg=meta_reg,
                      hands=hands_setup, outputs=outputs_setup, experiments=experiments_setup,
                      devices=devices_setup, made=made, warm=True)
    hand_settings, output = made.hands, made.outputs
    device_reg, dream_io, style_io, transfer_io, awake, segmenters = made.devices
    s, reg, router = deck.view, deck.reg, deck.router
    clock, loaded_patch = deck.clock, deck.loaded_patch
    # deck 2: its own look over the same meta controller, sources and
    # clock, and a renderer of its own states on the render context. Nothing points at it: no
    # controller, no page, no undo, no file. Built now, not on a fade's first
    # frame: compiling its shaders then would stall the room
    glfw.make_context_current(root_win)
    renderer2 = renderer.sibling()
    # a delay on the tempo takes its picture on the one clock's beat
    renderer.tempo = renderer2.tempo = clock
    renderer2.segment_cfg = renderer.segment_cfg
    # the meta controller's wires, on both: either deck can be on air
    renderer2.cloud_source, renderer2.poi_source = renderer.cloud_source, renderer.poi_source
    renderer2.hands_devices = renderer.hands_devices
    channels2 = Channels(sources=media.state.sources)
    renderer2.media = channels2
    rendering.append(renderer2)
    deck2 = Deck.beside(deck, renderer=renderer2, media=channels2)
    renderer2.hands_router = deck2.router       # the guide lights what its table routes
    deck2.learn.devices = device_reg                   # what can be armed, on either deck's Learn
    _share_experiments(deck.reg, deck2.reg, poi_cfg=poi.configured(cfg))
    # the owner of the two decks: every holder's pointer, each on
    # deck 1 and moved by nothing yet. Each handle reads through its own from here
    meta = MetaController(deck, deck2, players, mix=mix)
    if surface_list is not None:        # each display's surface: a step on the meta stack
        meta.undo.holds(Kept(surface_list))
    meta.device_undo.audio = audio            # each analyzer device's own undo stack
    meta.device_undo.control = control        # …which puts back the band patch it was on
    fade = Fade(deck, deck2, mix, ctx, dream=dream_io, style=style_io, transfer=transfer_io,
                pointer=meta.on_air_pointer)
    media.seat(meta)
    meta.fade = fade                   # whose warm draw a load's own fade waits for
    fade.said = lambda text: library.say(warning=text)    # a warm draw's failure, at once
    # the patches' thumbnails: a save's picture of its deck, to the file beside the patch
    patch_thumbs = PatchThumbs(library, lambda: meta.decks, Snapshot(ctx))
    library.pointer = meta.panel_pointer
    # the playlist: ticked by the meta controller, said in its pane section
    meta.playing = stage.playing = playlist.Playing(meta, library, fade)
    playlist.register(deck.reg, meta.playing)
    playlist.at_launch(meta.playing, library.meta_state)     # `plays` in the meta controller
    device_reg.point(meta.pointer, meta.panel_pointer)
    # the control API: a client's batches land after every listed device, in the
    # scene-setter slot, on the deck its pointer is on (a new one: the panel's)
    api = control_api.Surface(meta=meta, audio=audio)
    api.devices, api.control = device_reg, control      # what a removal question asks over
    api.display_rows = stage.displays       # which display shows what, None with --laptop
    # what the media verbs and reads reach besides: the folder, the outputs, the
    # recorder and where this Mac's NDI out is kept (the audio engine is the surface's own)
    api.folder, api.outputs = media.folder, stage.outputs
    api.recorder, api.home = stage.recorder, stage.publish_home
    api.output = stage.output               # the render window's overlay, which OUTPUT reads
    api.fade = fade                         # the SYSTEM page's GPU blocks (`status`)
    # GRAPH's canvas pictures (`pictures`): what lies behind the canvas, and the inset
    api.preview, api.monitor = stage.preview, stage.monitor
    # the pictures a client in another process asks for: published over Syphon on
    # this Mac, kept by a stand-in elsewhere (`media.remote.engine_shared`)
    api.shared = remote_pictures.engine_shared(syphon_out if sys.platform == "darwin" else None)
    # `panel:graph` is the canvas a panel process publishes, a Syphon server's picture as any other
    syphon = device_reg.first("syphon")
    api.panel_graph = PanelSource(None, remote=syphon.named(api.shared.server(shared_pictures.GRAPH))
                                  if hasattr(syphon, "named") else None)
    media.state.resolver.builtin[PANEL_GRAPH] = api.panel_graph
    device_reg.clients = control_api.ClientsDevice(api)
    node_desk.install(meta, device_reg)     # what each deck's patch points its desks at
    # who holds what names a pad's rows, so the list is read again when it
    # changes; a mapping on either deck moves the controller mapped
    meta.on_players.append(lambda: device_reg.apply(device_reg.entries))
    meta.presence = lambda role: device_reg.presence(role)        # what an undo of a move asks
    device_reg.listeners.append(lambda: meta.reseat())    # the list can change who holds a role
    for on in meta.decks:
        on.learn.mapped = lambda b, on=on: device_reg.mapped(on, b)
    # the panel's process, when it has one: started once the frames run, watched
    # off the frame, said on the event feed and SYSTEM (`panelwatch`)
    served = getattr(device_reg.first("control"), "io", None)
    panel_watch = panelwatch.Watch(panel_mode, panelwatch.command_for(served.folder, laptop=args.laptop)
                                  if served is not None else [])
    api.panels = panel_watch
    # what reads this Mac's controllers, Kinects and sound inputs, each in a process of its own (`sourcewatch`); started
    # here, so they are there as the frames begin
    source_watch = sourcewatch.Watches(home=library.machine)
    source_watch.follow(served)
    api.source_watch = source_watch
    api.computers = Computers(library.machine)     # other computers' sources, let in once paired
    file_watch = filewatch.start()      # what stats the files hot reload watches, off the frame
    # the live objects that get re-classed on a hot reload; re-evaluated
    # each swap so recreated ones (an analyzer's trackers at a new rate) count
    reloader = HotReloader(targets=lambda: [
        *panel_watch.targets(),
        *source_watch.targets(),
        *api.computers.targets(),
        (file_watch, "filewatch", "Watch"),
        # the deck's objects (deck.py): the renderer and its
        # parts, the view state, the registry and every param, the marks,
        # undo, the router, the loadable patches, learn and the banks
        *deck.targets(),
        # deck 2, its channels, and the fade
        *deck2.targets(),
        *meta.targets(),
        (channels2, "media.channels", "Channels"),
        *[(ch, "media.channels", "Channel") for ch in channels2.channels.values()],
        (fade, "deck", "Fade"),
        (mix, "deck", "Mix"),
        (media.state, "media.channels", "Channels"),
        (media.state.sources, "media.channels", "MediaSources"),   # the meta controller's half
        *[(ch, "media.channels", "Channel") for ch in media.state.channels.values()],
        (media.folder, "media.folder", "MediaFolder"),
        (control, "control", "Control"),
        (audio, "audio", "AudioEngine"),
        *audio.targets(),
        (output, "overlay", "Output"),
        (output.backend, "overlay", "GlfwBackend"),
        # the later render outputs; a presenter rebuilds its
        # programs at its next present, in its own context
        *[(sl.output, "overlay", "Output") for sl in slots[1:] if sl.output is not None],
        *[(sl.output.backend, "overlay", "GlfwBackend") for sl in slots[1:] if sl.output is not None],
        *[(sl.presenter, "outputs", "Presenter") for sl in slots if sl.presenter],
        *[(a.output, "overlay", "Output") for sl in slots for a in sl.also],
        *[(a.output.backend, "overlay", "GlfwBackend") for sl in slots for a in sl.also],
        *[(a.presenter, "outputs", "Presenter") for sl in slots for a in sl.also],
        *([(display_list, "displays", "DisplayList")] if display_list is not None else []),
        *([(stage.displays, "displays", "Running")] if stage.displays is not None else []),
        *([(surface_list, "surfacelist", "SurfaceList")] if surface_list is not None else []),
        *([(plug, "hotplug", "Hotplug"), (plug.backend, "overlay", "GlfwBackend"),
           *[(h.output, "overlay", "Output") for h in plug.held],
           *[(h.presenter, "outputs", "Presenter") for h in plug.held]] if plug is not None else []),
        (root, "outputs", "Root"),
        (root.frame, "outputs", "Offscreen"),
        (root.pacer, "pacing", "Pacer"),
        (root.pacer.floor, "pacing", "Floor"),
        (library, "library", "Library"),
        (library.meta_state, "library", "MetaState"),
        *([(hand_settings, "hands.core", "HandSettings")] if hand_settings else []),
        *([(dream_io, "dream", "DreamWorker")] if dream_io else []),
        # the devices' adapters, the shims and the registry (devices.py):
        # re-evaluated each swap, so a device the list brought in counts
        *device_reg.targets(),
        *world.targets(),         # the world, its objects, bodies and puppets
    ], watchers=[library])
    if stage.displays is not None:
        # the windows follow the rows and the connected list from here on
        plug = Hotplug(glfw, stage.displays, root, None, output, seen=placement.load(home),
                       hold_s=float(cfg.get("output", {}).get("unplug_hold_s", 3.0)),
                       sizes=(RENDER_SIZE, CONTROL_SIZE), title=TITLE,
                       overlay=_overlay_allowed(cfg), notes=cfg.setdefault("notes", []),
                       say=library.say, warn=lambda text: library.say(warning=text))
        stage.displays.plug = plug
        stage.displays.screens = lambda: plug.screens
    api.reloader = reloader
    if router.table.said:                       # what the launch found in meta.desk
        cfg["notes"].append(router.table.said)
    # the panels' own key rows (navigation.json), which the table's settle a chord with
    nav = navtable.Table.load(home / navtable.FILE)
    if nav.said:
        cfg["notes"].append(nav.said)
    stage.nav_chords = nav.chords()
    # keys from every render window (`hotplug.py` points them at what's open, as is
    # the mouse) and from every panel session, as each last said (`surface.keys`)
    keys = Keys(render_win, [w for w in _slot_windows(slots) if w is not render_win],
                panels=lambda: device_reg.clients.panel_keys())   # (read off the class: a reload)
    # what ⌘Z goes by: where the panel heard last says the mouse is; read off the
    # class each time, as a reload re-classes `Keys`
    undos.where(lambda: keys.where())
    def on_drop(_win: Any, paths: Any) -> None:    # (pyGLFW passes the list of paths)
        api.dropped(list(paths))                    # the first panel's to take in

    # on output 1's window, the engine hands a dropped file to a panel
    # (`Surface.dropped`): a media cell
    # (pyGLFW's stub types the callback (window, int, str); it is called (window, paths))
    if render_win is not None:              # (no display shows output 1)
        glfw.set_drop_callback(render_win, on_drop)  # pyright: ignore[reportArgumentType]
    windows_hand = Hand("window", lambda: api)     # the output windows' mouse and keys
    mouse = Mouse(render_win, reg, s, slots[0].switches,          # the mouse: output 1 only
                  pointer=meta.pointer(MOUSE),
                  surface=(None if surface_list is None else
                           lambda: surface_list.get(slots[0].display)), hand=windows_hand)

    def draw_render(dt: float) -> None:
        # every render output: drawn on the root's context, presented, the
        # pacing window swapped last (_draw_render); the deck on air
        on_air = meta.on_air
        _draw_render(on_air.renderer, ctx, on_air.view, slots, root, render_watch,
                     preview=stage.preview, monitor=stage.monitor, fade=fade,
                     panel_deck=meta.panel, surfaces=surface_list, recorder=recorder,
                     thumbs=patch_thumbs, shared=api.shared, syphon=syphon_out)

    # the stall log: a 2 s whole-loop stall, a raising render draw, or 2 s with
    # no render frame presented while the panel runs, each with every thread's
    # stack; kill -USR1 dumps on demand
    loaded[0] = lambda: meta.on_air.loaded_patch.current
    # with two or more outputs the stall is "no output presented", and one
    # output dark while another presents is a warning naming it
    # (a further display counts: its window is a picture too). What's open now, each time:
    # a display gone isn't a stall, and a picture that stopped still is
    def opened() -> list:
        return [*((sl.label, sl.output) for sl in slots if sl.opened and sl.output is not None),
                *((f"{sl.label} on {a.display}", a.output) for sl in slots for a in sl.also)]

    def first_state() -> dict:
        # output 1's window, else the first there is: a projector that stopped is said, whichever
        open_now = opened()
        return open_now[0][1].backend.window_state(open_now[0][1].win) if open_now else {}

    render_watch = RenderWatch(
        watchdog,
        info=first_state,
        outputs=lambda: [(label, o.backend.window_state(o.win)) for label, o in opened()])
    api.watchdog = watchdog                 # the SYSTEM page's stall line (`status`)
    frame_times = FrameTimes()              # its frame-time card: the loop's last frames
    api.frames = frame_times
    gpu_layer = gpu.Gpu()                   # each frame's stages, the hitch log, deferred GPU work
    api.gpu = gpu_layer                     # `probe stages`, and the panels' pressure feed
    api.render_watch = render_watch         # the red banner (`alerts`) and its dismiss
    # what a panel shows of this launch (`Surface.launch`); the notes are the
    # live list, so one said later reaches SYSTEM too
    api.launch_facts = {"config_error": cfg.get("error", ""), "config_notes": cfg.setdefault("notes", []),
                        "dream_error": stage.dream_error, "start_screen": library.launch == LAUNCH_SCREEN}

    def dream_check(on: Deck, name: str | None) -> None:
        # a loadable patch that asks for the dream — the dream effect in its
        # graph, on — with no worker to dream: the dream passes
        # its picture through. Said on the banner (until dismissed), logged
        # once. The deck it landed on, either
        if dream_io is None and deck_dreams(on):
            why = stage.dream_error or "dream.enabled is false in machine.json"
            render_watch.warn(f"{name} turns the dream on, but there is no dream worker ({why}); "
                              "the dream passes its picture through")
    for on in meta.decks:
        on.loaded_patch.listeners.append(lambda name, on=on: dream_check(on, name))
        on.loaded_patch.listeners.append(lambda name, on=on: fade.ask_warm(on))
    dream_check(deck, loaded_patch.current)          # the startup loadable patch has already landed

    # both exits close the publishers, in the root's context
    publishers = _Closer(lambda: _close_each((lambda: _close_publishers(root_win, slots),
                                              recorder.close,
                                              *(p.close for p in (stage.preview, stage.monitor)
                                                if p is not None),
                                              *([api.shared.close] if api.shared is not None
                                                else []),
                                              fade.close)))

    def all_windows() -> list:            # both exits destroy these before terminate, the root last
        return [*(plug.windows() if plug is not None else ()),
                *(a.win for sl in slots for a in sl.also), *(sl.win for sl in slots[1:]),
                slots[0].win, root_win]

    def save_windows() -> None:           # both exits: quit below, ⌘R in _restart
        if args.laptop or windowless:     # the kept places stay as they were
            return
        _save_windows(home, slots[0].win, None, output,
                      [sl.output for sl in slots[1:]], slots,
                      plug.away_spots() if plug is not None else None)

    # the flat handles are the deck's, so `frame` is unchanged
    host = Host(reg=deck.reg, view=deck.view, control=control, audio=audio, router=deck.router,
                clock=clock, lfos=deck.lfos, keys=keys, mouse=mouse, output=output, hand=windows_hand,
                renderer=deck.renderer, stage=stage, reloader=reloader,
                render_current=lambda: glfw.make_context_current(root_win),
                draw_render=draw_render,
                restart=lambda: _restart(audio, (watchdog, file_watch, panel_watch, source_watch, awake, *host.adapters,
                                                 publishers, segmenters,
                                                 *([display_list] if display_list else []),
                                                 *([surface_list] if surface_list else [])),
                                         save=save_windows, windows=all_windows()),
                quit=lambda: glfw.set_window_should_close(root_win, True),
                devices=device_reg, dream_io=dream_io, style_io=style_io, transfer_io=transfer_io, learn=deck.learn, render_watch=render_watch,
                undo=deck.undo, media=media, recorder=recorder,
                outputs=_outputs_now(slots), deck=deck,
                off_air=meta.parked, stacks=(*meta.stacks, meta.device_undo), on_air_pointer=meta.on_air_pointer,
                panel_pointer=meta.panel_pointer, keys_pointer=meta.pointer(KEYS), meta=meta,
                world=world, gpu=gpu_layer)

    def rewired() -> None:
        # what holds a window, as the displays came or went (`hotplug.py`)
        keys.render_win = slots[0].win
        keys.more = tuple(w for w in _slot_windows(slots) if w is not slots[0].win)
        mouse.aim(slots[0].win)
        host.outputs[:] = _outputs_now(slots)

    if plug is not None:
        plug.wired = rewired
        plug.start()

    # smoke-test escape hatch: HYPERSPACE_FRAMES=n closes after n frames
    frames_left = int(os.environ.get("HYPERSPACE_FRAMES", "0")) or None

    if panel_mode == panelwatch.PROCESS:
        if served is None:
            panel_watch.why = "no control server to attach to"
            print(f"panel: not started: {panel_watch.why}", file=sys.stderr, flush=True)
        else:
            panel_watch.start()
    watchdog.start()          # last, so startup is not a stall
    # and the handler again: anything opened above (PortAudio, a driver) may
    # have installed its own SIGINT handler over ours
    _install_quit_signals(quitting)

    # the engine serves control or does not run: a server that would not open is said, and it goes
    unserved = args.engine and getattr(device_reg.first("control"), "io", None) is None
    if unserved:
        d = device_reg.first("control")
        print(f"engine: the control server did not open: {d.status if d is not None else 'not listed'}",
              file=sys.stderr, flush=True)
        quitting.at = time.perf_counter()

    last = time.perf_counter()
    first_frame = True
    # the loop ends when a person closes a window, a client's `quit` or the smoke
    # run closes the root, or when
    # a Ctrl-C asked (`_install_quit_signals`). A window whose display went is
    # `hotplug.py`'s to close, and is in no slot by then
    try:
        while not (quitting.asked
                   or any(glfw.window_should_close(w) for w in _slot_windows(slots))
                   or glfw.window_should_close(root_win)):
            if frames_left is not None:
                frames_left -= 1
                if frames_left <= 0:
                    glfw.set_window_should_close(root_win, True)
            if display_list is not None:
                display_list.look()        # memory: its worker does the disk
            if surface_list is not None:
                surface_list.look()
            glfw.poll_events()
            if fronting.take() and not panel_watch.front():
                # activates the app too; with no panel, output 1's window
                front = slots[0].win
                if front is not None:
                    _quiet(lambda w=front: glfw.focus_window(w))
            panel_watch.tick(api)           # what the panel's watch saw: the event feed, the log
            served = getattr(device_reg.first("control"), "io", None)
            source_watch.follow(served)
            api.computers.follow(served)
            source_watch.tick(api)
            if plug is not None:
                plug.between_frames()      # a display came or went: never inside the poll, or a frame
            # the one frame clock: keys' hold timing, the tempo clock and the
            # LFOs all read this `now` (the file watchers keep their own)
            now = time.perf_counter()
            took = now - last
            dt = min(took, 0.05)
            last = now
            frame_times.add(took)

            gpu_layer.begin_frame()
            frame(host, now, dt)
            gpu_layer.run_deferred()       # what waits for budget, before the swap

            root.pacer.end_frame()     # the floor: a swap that didn't wait can't run the loop away
            gpu_layer.mark("swap")
            gpu_layer.end_frame()      # the frame's row and the hitch log; fences count it
            watchdog.pet(now)          # a frame completed: one float write
            if first_frame:
                first_frame = False
                print(FIRST_FRAME.format(s=time.perf_counter() - LAUNCHED), flush=True)

    except KeyboardInterrupt:
        # something replaced our handler after the line above and the signal
        # unwound the stack after all: quit the way a Ctrl-C does, and take the
        # handlers back, so the grace window's escape hatch stays open
        if quitting.at is None:
            quitting.at = time.perf_counter()
        _install_quit_signals(quitting)

    _quiet(save_windows)      # where the windows are, for the next launch (placement.py)
    _quiet(library.close_meta)    # the meta controller as it is now (metastore.py)
    # the watchdog first: teardown is no stall
    if display_list is not None:
        _quiet(display_list.close)
    if surface_list is not None:
        _quiet(surface_list.close)
    close_all(audio, watchdog, file_watch, panel_watch, source_watch, awake, *host.adapters, publishers,
              segmenters)
    _destroy_windows(all_windows())   # every window before terminate: the exit crash
    glfw.terminate()
    # the quit is done: the hard exit is disarmed and SIGINT is whoever's it was
    _restore_quit_signals(quitting)
    fronting.restore()
    if held is not None:
        held.release(keep_log=unserved)     # the last thing: a new engine may start from here
    if unserved:
        raise SystemExit(1)


PROCESS_NAME = "Hyperspace"


def run() -> None:
    """The console entry point: the process moved into the engine's app bundle
    and named, then `main`.

    Named so that `ps`, `pgrep -x`, `pkill -x` and `killall` find the app where
    they would find python: `PROCESS_NAME`, or the bundle's name where one is
    built (`macapp`), since on macOS the title is the Dock's name too. Done here
    and not in `main`, so a tool that calls `main` inside its own process keeps
    its own name. A restart execs this entry point again, and the new image does
    both the same way. The title replaces the whole command line `ps` prints,
    flags included."""
    macapp.enter(macapp.ENGINE)
    inside = macapp.inside()
    setproctitle.setproctitle(macapp.NAMES[inside] if inside else PROCESS_NAME)
    main()


if __name__ == "__main__":
    run()
