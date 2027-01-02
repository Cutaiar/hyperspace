"""The control window as a process of its own: ``hyperspace panel``, or
``python -m hyperspace.panelmain``.

    hyperspace panel [--dir DIR] [--supervised] [--frames N] [--pace MODE]

It finds the engine through the engine's folder (``--dir``, else
`daemon.folder`: ``control.json``, and ``owner.json`` whose token admits
the ``panel`` role), says hello in the ``panel`` role over the wire
(`surface.wire.remote.Connection`), opens its own GLFW window with its own
GL context (shared with no other) and imgui, and builds `ui.Panel` with no
engine handle: every page reads and writes through its client
(`ui_client.PanelClient` over `remote.RemoteSurface` and
`remote.RemoteDevice`). Its frame: a sleep until the moment output 1's
picture is best read (`media.remote.Pictures.wait`, the window's swap not
waiting on its display), the window's events, imgui's new frame,
`PanelHost.keys` handed the window and the panel (`ui_keys.frame`: the
window's keys sent as a ``keys`` message, the panel's own rows), the
surface's `tick` (one read request a frame), the panel drawn, imgui
rendered, the GRAPH canvas grabbed into its tap when the engine reads
``panel:graph`` from this panel (`replay.grab`), the buffers swapped.
That sleep and swap are the default pacing; ``--pace`` (else ``panel.pace``
in ``machine.json``) picks another of `media.remote.PACINGS`
(`media.remote.Pacing`): swaps on the display's refresh, the pictures read
at the frame's start (``vsync``) or just before it renders (``late``), or
the default only while the inset is shown (``shown``).

**Its own frame times.** The engine's frame says nothing of this loop's, so
the process keeps its own (`PanelHost.times`, a `frametimes.PanelFrames`):
each frame, the part of it that took the time (the pacing's sleep, the
events, the wire, the pictures, the pages, the render, the swap) and its
hitches. SYSTEM draws them from here (the panel's ``own_frames``), so they move
when the wire does not, and once a second they are said to the engine
(`RemoteSurface.say_frames`) for ``hyperspace probe``, with the read longest
without a fresh answer. A panel stuck inside a frame says nothing: how long
ago it was heard is the probe's to say.

**The engine's pictures** reach it through `media.remote.for_this_mac`, the
client's pictures seam: output 1 and the atlases read over Syphon into this
process's own context (a stand-in off macOS), and GRAPH's canvas published
back while the engine reads it. Files dropped on its window are its own
(`ui_media.on_drop`); its file dialogs are its own process's (`ui_dialog`).

**Its own preferences** are this Mac's, read and written here: the window's place in ``machine.json``'s
``windows`` (``control``, `placement`), GRAPH's in its ``panel``
(`ui_pane`), the panel's own rows in ``navigation.json`` (`ui_nav`), all in
the machine home (`library.home`).

**The engine going.** When the engine stops answering, or an engine
started again in its place no longer knows the session (`Connection.lost`),
the panel says so on its window and connects again once an engine serves
from the folder, as a new session, its pages read afresh. While it has no
session its loop waits on the window's events for `IDLE_S` a frame, so it
costs next to nothing and still answers the mouse at once; ``--supervised`` (an engine that started
this process) exits instead, as it does when the engine says ``bye``
unasked, and when its stdin ends (the supervisor holds it). It says ``bye``
and exits 0 (`CLOSED`) only when its window is closed (or ``--frames`` ran
out). A supervised panel whose window is closed (⌘Q included) asks the engine
to quit first; one started by hand closes only itself. Any other end (SIGINT, SIGTERM, the engine gone or saying ``bye``, its
stdin ended) exits 1 (`GONE`), which a supervisor reads as a panel to start
again.

**Hot reload.** The panel's modules (`hotreload.MODULES`) are watched in
this process as the engine watches them in its own: a save is taken in at
the next frame, the panel and its client re-classed in place
(`PanelHost.targets`), and a save that does not take is said on stderr and
on the panel's banner (`PanelHost.reload`). This module is the cold core,
as `app` is the engine's: a change to it needs the panel restarted
(``hyperspace panel restart``).

A read the wire refuses is said in the engine's words where it would be drawn (GRAPH's canvas,
`PanelClient.graph_refused`).

Imports the panel (`ui`, `ui_client`, `ui_keys`, `ui_media`, `ui_nav`), the
wire's panel side (`surface.wire.remote`), the pictures' (`media.remote`,
`outputs.CanvasTap`, `replay`) and the hosts' leaves (`controlwindow`,
`placement`, `config`, `daemon`), `frametimes`, `hotreload` and `ui_pane`'s settings; nothing of the engine's frame."""

from __future__ import annotations

import argparse
import contextlib
import os
import signal
import sys
import threading
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

import glfw
import moderngl
from imgui_bundle import imgui

from . import (
    config,
    daemon,
    frametimes,
    glfwreads,
    macapp,
    machinestore,
    navtable,
    placement,
    replay,
    ui,
    ui_client,
    ui_keys,
    ui_media,
    ui_pane,
    ui_patch_browser,
)
from .controlwindow import CONTROL_SIZE, TITLE, Front
from .hotreload import HotReloader
from .imgui_gl import ControlRenderer
from .library import home as library_home
from .media import remote as remote_pictures
from .multitouch import install as install_multitouch
from .outputs import CanvasTap
from .pinch import install as install_pinch
from .surface.wire import remote
from .ui import Panel, apply_style, load_fonts

NAME = "panel"             # the name the panel says hello as
ID_ENV = "HYPERSPACE_PANEL_ID"   # a supervisor's number for this panel, said in the title
CLOSED, GONE = 0, 1         # the exit codes: the window closed (or --frames ran out); anything else
RETRY_S = 0.5              # how often a panel that lost its engine looks for one
IDLE_S = 0.1               # a frame's wait for the window's events while there is no session
QUIT_ASK_S = 2.0           # how long a closed window waits to hear the engine is quitting
PACE_KEY = "pace"          # this Mac's pacing in machine.json's ``panel`` (`media.remote.PACINGS`)
WAITING = "waiting for the engine at {where}: {why}"
KEPT = frozenset({"describe"})   # reads the panel keeps itself, asked again only when they change: never stale
LOST = "the engine stopped answering; looking for it again"


def _args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="hyperspace panel", description=(
        "The control window as a process of its own, a client of this user's engine."))
    p.add_argument("--dir", type=Path, default=None,
                   help="the engine's folder (default: $HYPERSPACE_ENGINE, else ~/.hyperspace/control)")
    p.add_argument("--supervised", action="store_true",
                   help="started by the engine: exit when it goes, rather than wait for another")
    p.add_argument("--laptop", action="store_true",
                   help="one screen, as the engine's --laptop: the controls on the primary screen, "
                        "this Mac's remembered place for them neither used nor overwritten")
    p.add_argument("--frames", type=int, default=0, metavar="N",
                   help="exit after N frames (0: run until the window closes), and say its rate, "
                        "its CPU a frame and the share of each picture's frames it saw")
    p.add_argument("--pace", choices=remote_pictures.PACINGS, default=None,
                   help="how the loop keeps pace: sleep to output 1's frames ('paced', the default), "
                        "swap on the display's refresh and read at the frame's start ('vsync') or "
                        "just before rendering ('late'), or 'paced' only while the inset is shown "
                        "('shown'); default: machine.json's panel.pace, else 'paced'")
    return p.parse_args(argv)


def pace_of(args: argparse.Namespace, home: Path) -> str:
    """The loop's pacing: ``--pace``, else this Mac's ``panel.pace``, else the default."""
    return remote_pictures.pacing_of(args.pace or ui_pane.read_doc(home).get(PACE_KEY))


class PanelHost:
    """The panel's process: its window, imgui, the panel and its session.
    `pictures`, a pictures seam (`media.remote.Pictures`), is handed to
    every `PanelClient` it makes, None: no picture of the engine's; `keys`,
    if set, is called once a frame after imgui's new frame with the window
    and the panel; `made`, if set, is handed the panel once it is built."""

    def __init__(self, folder: Path, *, supervised: bool = False, pictures: Any = None,
                 keys: Callable[[Any, Panel], None] | None = None,
                 made: Callable[[Panel], None] | None = None):
        self.folder, self.supervised = folder, supervised
        self.pictures = pictures
        self.keys, self.made = keys, made
        self.reader: Any = None             # the window's key reader, when this process made it
        self.conn: remote.Connection | None = None
        self.api: remote.RemoteSurface | None = None
        self.panel: Panel | None = None
        self.said = ""                      # why there is no session now, drawn on the window
        self.tried = 0.0
        self.frames = 0
        self.quitting = False
        self.connects = 0                   # sessions made, the first included
        self.started = 0                    # the session whose start screen was opened
        self.times = frametimes.PanelFrames()   # this loop's own frames (see the module)

    # ---- the session ----

    def connect(self) -> bool:
        """A session with the engine, the panel built or handed its new client; False: none yet."""
        self.tried = time.monotonic()
        try:
            conn = self.times.timed(frametimes.WIRE, remote.Connection.connect)(self.folder, name=NAME)
        except remote.EngineGone as e:  # read off the module: a reload makes it again
            self.said = WAITING.format(where=self.folder, why=e.words)
            return False
        except Exception as e:  # noqa: BLE001 — what the engine's files say is never the panel's end
            self.said = WAITING.format(where=self.folder, why=f"{type(e).__name__}: {e}")
            return False
        self.times.wrap(conn, frametimes.WIRE, "ask", "pump")
        api = remote.RemoteSurface(conn, remote.NoPictures())
        self.times.wrap(api, frametimes.WIRE, "tick")
        client = ui_client.PanelClient(api, remote.RemoteDevice(conn), pictures=self.pictures,
                                       held=lambda: any(imgui.is_mouse_down(b) for b in (0, 1, 2)))
        self.conn, self.api, self.said = conn, api, ""
        self.connects += 1
        self.say_frames(now=True)           # who this panel is, before a first frame that may be long
        if self.panel is None:
            self.panel = ui.Panel(None, None, client=client)     # the class as reloaded, if it was
            self.panel.__dict__["own_frames"] = self.times    # SYSTEM's panel card
            if self.made is not None:
                self.made(self.panel)
        else:
            self.panel.client = client
        return True

    def take_launch(self) -> None:
        """What the engine's launch found, onto the panel once it has answered:
        read every frame, so a note the engine adds later is shown too. The
        start screen is only ever opened here; the panel closes it."""
        panel = self.panel
        client = panel.__dict__.get("client") if panel is not None else None
        got = client.launch() if client is not None else None
        if panel is None or got is None:
            return
        panel.config_error, panel.config_notes = got["config_error"], got["config_notes"]
        panel.dream_error = got["dream_error"]
        if got["start_screen"] and self.started != self.connects:
            self.started = self.connects
            ui_patch_browser.show_start(panel)

    def drop(self, said: str) -> None:
        """The session let go (the engine went): said on the window."""
        conn, self.conn, self.api = self.conn, None, None
        if conn is not None:
            conn.failed = True              # no bye to an engine that does not answer
            with contextlib.suppress(Exception):
                conn.close()
        self.said = said
        self.tried = time.monotonic()       # said for `RETRY_S` at least before the next try

    def quit_engine(self) -> None:
        """The engine that supervises this panel asked to quit, as its window was closed."""
        if self.conn is None and not self.connect():
            print(f"panel: the engine was not asked to quit: {self.said}", file=sys.stderr, flush=True)
            return
        assert self.conn is not None
        got = self.conn.ask({"op": "quit"}, timeout=QUIT_ASK_S)
        if got.get("op") != "quitting":
            words = (got.get("refusal") or {}).get("words", got)
            print(f"panel: the engine was not asked to quit: {words}", file=sys.stderr, flush=True)

    def close(self) -> None:
        conn, self.conn = self.conn, None
        if conn is not None:
            with contextlib.suppress(Exception):
                conn.close()

    def targets(self) -> list[tuple]:
        """The live objects a hot reload re-classes in this process
        (`hotreload.HotReloader`): the panel, its client and what the
        client holds, and the on-screen pad's canvas once drawn."""
        panel = self.panel
        if panel is None:
            return []
        client = panel.__dict__.get("client")
        pad = panel.__dict__.get("_pad_nvg")
        nav = panel.__dict__.get("nav")
        wire = [(o, "surface.wire.remote", type(o).__name__) for o in
                (self.conn, self.api, getattr(client, "device", None)) if o is not None]
        # the session's `Client`, which the surface tells from an argument by its class
        me = getattr(client, "me", None)
        if me is not None:
            wire.append((me, "surface.clients", "Client"))
        return [(panel, "ui", "Panel"),
                *wire,
                *(client.targets() if client is not None else []),
                *([(pad, "ui_pad_nvg", "Surface")] if pad is not None else []),
                *([(self.reader, "ui_keys", "Reader")] if self.reader is not None else []),
                *([(nav, "navtable", "Table"), *((r, "navtable", "Row") for r in nav.rows)]
                  if nav is not None else [])]

    def reload(self, reloader: Any) -> None:
        """A panel module saved since the last look is taken in (`reloader.poll`):
        said once on stderr, and a failed reload on the panel's banner until a
        good one replaces it."""
        was = reloader.error
        swapped = reloader.poll()
        panel = self.panel
        if reloader.error and reloader.error != was:
            print(f"hot reload: {reloader.error}", file=sys.stderr, flush=True)
            if panel is not None:
                panel.hot_error = reloader.error
        elif swapped:
            print(f"hot reload: {reloader.status}", file=sys.stderr, flush=True)
            if panel is not None and panel.hot_error == was and was:
                panel.hot_error = ""

    def say_frames(self, now: bool = False) -> None:
        """This loop's frames said to the engine when due, or `now`: its pid,
        `frametimes.PanelFrames.report`, and ``stalest``, the read longest
        without a fresh answer (None where the surface keeps no ages)."""
        api, due = self.api, self.times.due()
        if api is None or not (due or now):
            return
        ages: Any = getattr(api, "ages", None)
        said: Any = ages() if callable(ages) else {}
        old = {k: v for k, v in said.items() if k not in KEPT}
        name = max(old, key=lambda k: old[k]) if old else None
        api.say_frames({"pid": os.getpid(), **self.times.report(),
                        "stalest": None if name is None else {"read": name, "age_s": round(old[name], 1)}})

    # ---- the frame ----

    def frame(self, win: Any, dt: float, fps: float) -> None:
        """One panel frame, inside imgui's (`new_frame` has run)."""
        conn = self.conn
        if conn is not None and (conn.told_bye or conn.lost):
            if conn.told_bye or self.supervised:
                self.quitting = True
            self.drop(LOST)
        if self.conn is None and not self.quitting and time.monotonic() - self.tried >= RETRY_S:
            self.connect()
        panel = self.panel
        if self.keys is not None and panel is not None:
            self.keys(win, panel)
        if self.api is None or panel is None:
            self._waiting()
            return
        self.api.tick()
        self.say_frames()
        self.take_launch()
        panel.draw(dt, fps)
        self.api.flush()                # the frame's first asks, answered by the next frame

    def _waiting(self) -> None:
        io = imgui.get_io()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(io.display_size)
        imgui.begin("##waiting", None, imgui.WindowFlags_.no_decoration | imgui.WindowFlags_.no_move)
        imgui.text_wrapped(self.said or WAITING.format(where=self.folder, why="none yet"))
        imgui.end()


def _monitor(scr: list) -> int:
    """The screen the config gives the controls (``output.control_monitor``, a
    name settled to an index), or -1. DEBT: panel-window-ignores-display-rows"""
    try:
        oc = dict(config.load().get("output", {}))
    except Exception:  # noqa: BLE001 — a config that does not read leaves the place to memory
        return -1
    for note in placement.settle(oc, scr):
        print(note, file=sys.stderr)
    return placement.index(oc.get("control_monitor", -1), len(scr))


def placed(home: Path, scr: list, *, laptop: bool = False) -> tuple[tuple[int, int, int, int], str]:
    """Where the control window opens, and a note if any: where this Mac's
    store says it was, else on the screen the config gives it; with `laptop`,
    on the primary screen, the store not read."""
    if laptop:
        return placement.place("control", CONTROL_SIZE, scr, -1, None)
    return placement.place("control", CONTROL_SIZE, scr, _monitor(scr) if scr else -1,
                           placement.load(home).get("control"))


def _window(home: Path, laptop: bool = False) -> Any:
    """The control window where `placed` says, with a GL context of its own."""
    glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
    glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
    glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
    glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, True)
    scr = placement.screens(glfw)
    rect, note = placed(home, scr, laptop=laptop)
    if note:
        print(note, file=sys.stderr)
    title = f"{TITLE} — controls" + (f" {os.environ[ID_ENV]}" if os.environ.get(ID_ENV) else "")
    win = glfw.create_window(rect[2], rect[3], title, None, None)
    if not win:
        raise SystemExit("could not create the control window")
    if scr:
        glfw.set_window_pos(win, rect[0], rect[1])
    return win


def _save_place(home: Path, win: Any) -> None:
    """Where the control window is, in this Mac's store; a minimised one keeps its old place."""
    if glfw.get_window_attrib(win, glfw.ICONIFIED):
        return
    rect = (*glfw.get_window_pos(win), *glfw.get_window_size(win))
    placement.save(home, rect, [], placement.screens(glfw))


def _until_eof(stream: Any, then: Callable[[], None]) -> None:
    """Read `stream` until its end, then call `then`."""
    with contextlib.suppress(Exception):
        while stream.read(4096):
            pass
    then()


def main(argv: list[str] | None = None, *, host: PanelHost | None = None) -> int:
    """Run the panel until its window closes, it is told to go, or `--frames` run out; the exit code."""
    args = _args(argv)
    folder = args.dir if args.dir is not None else daemon.folder()
    host = host if host is not None else PanelHost(folder, supervised=args.supervised)
    stop = {"asked": False, "looping": False}

    def asked(*_a: Any) -> None:
        stop["asked"] = True
        conn = host.conn
        if conn is not None:            # a read it waits on now gives up rather than hold the quit
            conn.stopping = True
        # before the loop there is nothing of the panel's to keep, and its setup
        # (a hello to an engine that is quitting) may wait seconds: it goes now
        if not stop["looping"] and threading.current_thread() is threading.main_thread():
            raise SystemExit(GONE)

    def ended() -> None:            # the stdin's end, on its thread: the main thread asked as a signal is
        if stop["looping"]:
            asked()
        else:
            os.kill(os.getpid(), signal.SIGTERM)

    before = {s: signal.signal(s, asked) for s in (signal.SIGINT, signal.SIGTERM)}
    if args.supervised:             # the supervisor holds our stdin: its end is the supervisor's
        threading.Thread(target=_until_eof, args=(sys.stdin, ended), name="supervisor", daemon=True).start()
    fronting = Front().install()
    glfw.init_hint(glfw.COCOA_CHDIR_RESOURCES, False)   # in a bundle, paths stay the caller's
    if not glfw.init():
        raise SystemExit(daemon.no_display("GLFW failed to initialise"))
    glfwreads.hold(glfw)
    home = library_home()
    win = _window(home, args.laptop)
    glfw.make_context_current(win)
    pacing = remote_pictures.Pacing(pace_of(args, home), glfw.swap_interval)
    gl = moderngl.create_context()
    tap = CanvasTap(gl)
    feeds = None
    if sys.platform == "darwin":
        from .media.syphonclient import SyphonFeeds
        feeds = SyphonFeeds()
    pics = remote_pictures.for_this_mac(gl, tap=tap, feeds=feeds)
    if host.pictures is None:
        host.pictures = pics
    times = host.times
    times.wrap(host.pictures, frametimes.PICTURES, "frame", "read")
    if host.keys is None:
        reader = host.reader = ui_keys.Reader(win)
        host.keys = lambda w, panel: ui_keys.frame(panel, reader, imgui.get_io())
    glfw.set_drop_callback(win, lambda w, paths: ui_media.on_drop(w, paths))  # pyright: ignore[reportArgumentType]
    ctx = imgui.create_context()
    apply_style()
    load_fonts()
    impl = ControlRenderer(win)
    # the trackpad is heard only by the process whose window it is over: the
    # pinch GLFW drops, and where this Mac asks for it, every contact
    install_pinch()
    install_multitouch(machinestore.read(home, "trackpad").get("multitouch") is True)
    io = imgui.get_io()
    io.config_error_recovery = True
    io.config_error_recovery_enable_assert = False

    def made(panel: Panel) -> None:
        panel.graph_start_zoom = placement.window_zoom(glfw, win)
        panel.__dict__["nav"] = navtable.Table.load(home / navtable.FILE)    # its own rows (`ui_nav.table_of`)
        panel.__dict__["machine_home"] = home   # where the lighting rig is (`ui_lights`)

    host.made = made
    host.connect()
    reloader = HotReloader(targets=host.targets)     # the panel's modules saved: taken in live
    last = start = time.perf_counter()
    cpu0 = time.thread_time()
    frame_s = 0.0
    closed = False
    by_person = False               # the window closed, not `--frames` run out
    stop["looping"] = True
    try:
        while not (stop["asked"] or host.quitting):
            if glfw.window_should_close(win):
                closed = by_person = True
                break
            times.frame()
            times.at(frametimes.PACE)
            pacing.before(pics)
            times.at(frametimes.EVENTS)
            glfw.poll_events()
            if fronting.take():
                with contextlib.suppress(Exception):
                    glfw.focus_window(win)
            now = time.perf_counter()
            took, last = now - last, now
            frame_s = took if frame_s <= 0.0 else frame_s * 0.95 + took * 0.05
            imgui.set_current_context(ctx)
            impl.process_inputs()
            host.reload(reloader)
            imgui.new_frame()
            times.at(frametimes.DRAW)
            try:
                host.frame(win, min(took, 0.05), 1.0 / max(frame_s, 1e-6))
                client = getattr(host.panel, "client", None)
                if client is not None:
                    pacing.pressure = client.pressure()     # the engine pressed: fewer frames here
            except Exception as e:  # noqa: BLE001 — a page that raises costs its frame, never the process
                said = f"panel.draw: {type(e).__name__}: {e}"
                if host.conn is not None and host.conn.lost:
                    pass                                 # the engine went mid-frame: said at the next frame
                elif host.panel is not None:
                    if host.panel.hot_error != said:     # said once on stderr, with where
                        traceback.print_exc(file=sys.stderr)
                    host.panel.hot_error = said
            times.at(frametimes.RENDER)
            imgui.render()
            if pics.late:
                pics.read()
            impl.render(imgui.get_draw_data())
            if host.panel is not None:
                replay.grab(tap, impl, imgui.get_draw_data(), host.panel.canvas_px)
            times.at(frametimes.SWAP)
            glfw.swap_buffers(win)
            times.at(frametimes.PACE)
            host.frames += 1
            if args.frames and host.frames >= args.frames:
                print(f"panel: {host.frames} frames, connected {host.connects}×, "
                      f"{_measured(pics, pacing, host.frames, time.perf_counter() - start, time.thread_time() - cpu0)}",
                      flush=True)
                closed = True
                break
            pacing.after()
            if host.api is None:
                glfw.wait_events_timeout(IDLE_S)
    except KeyboardInterrupt:
        pass
    finally:
        if not args.laptop:             # a laptop run leaves the remembered place as it was
            with contextlib.suppress(Exception):
                _save_place(home, win)
        if by_person and host.supervised:       # one window to quit (a panel of its own closes only itself)
            host.quit_engine()
        host.close()
        if host.panel is not None:
            with contextlib.suppress(Exception):
                host.panel.close()
        with contextlib.suppress(Exception):
            pics.close()
        with contextlib.suppress(Exception):
            tap.close()
        impl.shutdown()
        imgui.destroy_context(ctx)
        glfw.destroy_window(win)
        glfw.terminate()
        fronting.restore()
        for s, h in before.items():
            signal.signal(s, h)
    return CLOSED if closed else GONE


def _measured(pics: Any, pacing: Any, frames: int, secs: float, cpu: float) -> str:
    """A ``--frames`` run in words: its pacing, its rate, its CPU and each picture's share seen."""
    seen = ", ".join(f"{s} {100 * v:.1f} %" for s, v in pics.seen().items() if v is not None)
    return (f"pace {pacing.mode}: {frames / max(secs, 1e-6):.1f} Hz, "
            f"CPU {1e3 * cpu / max(frames, 1):.2f} ms a frame; seen: {seen or 'none'}")


def run() -> None:
    """The console entry point: in the panel's app bundle where one is built."""
    macapp.enter(macapp.PANEL)
    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":
    run()
