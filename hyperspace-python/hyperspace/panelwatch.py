"""The panel in a process of its own, supervised by the engine: started with
the engine, started again after it crashes, stopped at the engine's quit,
and said on the event feed, the SYSTEM page and ``hyperspace engine status``.

Whether there is a panel is one choice a launch makes (`MODES`, the app's
``--panel``): ``process``, a process of its own this module supervises
(the default, `DEFAULT_MODE`); ``none``, no panel at all (``--no-panel``),
the engine serving its outside clients alone. The engine's process draws
no panel.

**The process.** `Watch` starts `command` (`command_for`: this interpreter
running ``hyperspace.panelmain`` with ``--dir`` the engine's control folder
and ``--supervised``), with ``HYPERSPACE_PANEL_ID`` its start's number, in a
session of its own (a terminal's Ctrl-C is the engine's, which stops it),
its stdin a pipe the engine holds. The pipe is the supervised panel's
``bye``: it reads its stdin and goes at end of file, which it reads too when
the engine ends however it ends (the kernel closes the pipe), so a panel
never outlives its engine.

**Exits.** An exit the engine asked for (its quit, a panel restart) is
neither reported as a crash nor restarted. Exit 0 is the panel closed by
the person at it, which asked the engine to quit first (`panelmain`): said
(``closed``) and not started again; an engine that did not hear it runs
on, and `restart` opens the panel again. Any other exit, or a signal, is a
crash: said (``exited``, its code or its signal), then the panel is
started again (``restarted``) after `BACKOFF_S` (the longer the more it
has crashed lately). A panel that crashes `CAP` times within `CAP_S` is
not started again, and says so (``given_up``); `restart` starts it.

**The threads.** The thread ``panel-watch`` (``<what>-watch``) starts the process, looks at
it every `LOOK_S` (`Popen.poll`, which never waits), starts it again and
stops it. The frame never waits on any of it: `tick`, once a frame, moves
what the thread saw onto the surface's event feed (`read.Watch.say`) and
the engine's log; `read` is a dict under a lock; `restart`, `front` and
`close` ask the thread and wake it. `close` waits for the stop, at the
engine's quit: the pipe closed, then SIGTERM after `BYE_S`, then SIGKILL
after `TERM_S`.

**Fronting.** `front` sends the panel `FRONT_SIGNAL`, the request from
outside that the app come to the front (the Raycast command's): the panel
process fronts its own window, as the app fronts itself.

**Hot reload.** Every field lives on the `Watch` (`targets`), never in this
module's globals; the thread's loop asks the class for each step, so a
reload's code runs from the next look.

A leaf: the standard library and `controlwindow`, itself a leaf."""

from __future__ import annotations

import collections
import contextlib
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .controlwindow import FRONT_SIGNAL

PROCESS, NONE = "process", "none"
MODES = (PROCESS, NONE)
DEFAULT_MODE = PROCESS
ENTRY = "hyperspace.panelmain"
ID_ENV = "HYPERSPACE_PANEL_ID"

LOOK_S = 0.05              # how often the thread looks at the process
BACKOFF_S = (0.5, 1.0, 2.0, 4.0, 8.0)   # the wait before a start after the 1st, 2nd … crash lately
CAP, CAP_S = 5, 60.0       # this many crashes within this many seconds: not started again
# a stop's waits, the pipe's and SIGTERM's together well inside the engine's
# hard deadline on its quit (`app.QUIT_HARD_S`), which the stop runs within
BYE_S = 2.0                # how long a stop waits for the panel to go once its pipe is closed
TERM_S = 1.5               # …and once it is sent SIGTERM, before SIGKILL
KILL_S = 2.0               # …and once it is sent SIGKILL

# the event feed's ``panel`` event's states
STARTED, EXITED, RESTARTED, GIVEN_UP, CLOSED, STOPPED = (
    "started", "exited", "restarted", "given_up", "closed", "stopped")
# the watch's own states, as `read` says them
OFF, RUNNING, WAITING = "off", "running", "waiting"

NONE_WORDS = "none: this engine runs with no panel (--no-panel)"
NO_PANEL_WORDS = "this engine runs with no panel: start it with --panel process for one"


def flags(p: Any) -> None:
    """``--panel`` and ``--no-panel`` on the argparse parser `p`, the app's
    and ``hyperspace engine start``'s alike; ``panel`` None when neither is
    given (`DEFAULT_MODE`, or `NONE` with ``--no-window``)."""
    g = p.add_mutually_exclusive_group()
    g.add_argument("--panel", choices=MODES, default=None,
                   help="the panel: a process of its own the engine starts, restarts and stops "
                        "('process', which runs the app as this user's engine), or none "
                        f"('none'); default {DEFAULT_MODE!r}, or 'none' with --no-window")
    g.add_argument("--no-panel", dest="panel", action="store_const", const=NONE,
                   help="no panel at all: --panel none")


def command_for(folder: Path | str, *, laptop: bool = False) -> list[str]:
    """How the engine starts its panel: this interpreter, the panel's entry,
    the engine's control folder and ``--supervised``; ``--laptop`` when the
    engine runs so, so the panel neither uses nor overwrites this Mac's
    remembered place for the controls either."""
    return [sys.executable, "-m", ENTRY, "--dir", str(folder), "--supervised",
            *(["--laptop"] if laptop else [])]


def exit_words(code: int) -> str:
    """A `Popen.returncode` in words: ``exit 1``, or the signal by name."""
    if code >= 0:
        return f"exit {code}"
    try:
        return signal.Signals(-code).name
    except ValueError:
        return f"signal {-code}"


def _ago(s: float) -> str:
    s = max(int(s), 0)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min {s % 60} s"
    return f"{s // 3600} h {s % 3600 // 60} min"


class Watch:
    """The panel's process, supervised (see the module). With `mode` other
    than ``process`` it starts nothing and says where the panel is.

    `command` is what is run (`command_for`); `spawn` makes the process
    (`subprocess.Popen`'s signature), `kill` signals it (`os.kill`'s) and
    `clock` is the monotonic clock: seams for the tests."""

    WHAT = "panel"              # what the process is, in its events
    words = "panel"             # …and in words
    CLOSES = True               # exit 0 is a person closing it, and no crash
    MODULE = "panelwatch"       # where the class is, for the hot reloader

    def __init__(self, mode: str = PROCESS, command: list[str] | None = None, *,
                 env: dict[str, str] | None = None, spawn: Callable[..., Any] = subprocess.Popen,
                 kill: Callable[[int, int], None] = os.kill, clock: Callable[[], float] = time.monotonic,
                 backoff: tuple[float, ...] = BACKOFF_S, cap: tuple[float, float] = (CAP, CAP_S),
                 stop_s: tuple[float, float, float] = (BYE_S, TERM_S, KILL_S)):
        if mode not in MODES:
            raise ValueError(f"panel = {mode!r}: one of {', '.join(MODES)}")
        self.mode = mode
        self.command = list(command or [])
        self.env = env
        self.spawn, self.kill, self.clock = spawn, kill, clock
        self.backoff, self.cap, self.stop_s = tuple(backoff), cap, stop_s
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.proc: Any = None
        self.state = OFF
        self.pid: int | None = None
        self.since = 0.0           # when the process now running started
        self.starts = 0            # processes started, every one
        self.crashes: collections.deque[float] = collections.deque()   # when each crash was seen, lately
        self.restarts = 0          # starts after a crash
        self.due = 0.0             # when a start waited for is due
        self.last = ""             # how the last process ended, in words
        self.why = ""              # what `read` says besides: a start that failed, the cap
        self.asked: list[str] = []          # "restart", "stop", "front": asked of the thread
        self.restarts_asked = 0    # restarts asked for (`restart`), every one
        self.restarts_done = 0     # …of them, carried out: the panel started again for them
        self.error = ""            # what the thread's last look raised, if it raised
        self.closing = False
        self.events: collections.deque[dict[str, Any]] = collections.deque()   # for `tick`
        self.thread: threading.Thread | None = None

    # ---- asked from the engine ----

    def start(self, thread: bool = True) -> Watch:
        """The process started, and the thread that watches it (with
        `thread` False, none: the caller calls `step`)."""
        if self.mode == PROCESS and self.thread is None and self.state == OFF:
            self._spawn(STARTED)
            if thread:
                self.thread = threading.Thread(target=self._run, name=f"{self.WHAT}-watch", daemon=True)
                self.thread.start()
        return self

    def restart(self) -> str | None:
        """The panel stopped, if it runs, and started again at once, the cap
        and any wait forgotten; the words why not, with no panel process."""
        if self.mode != PROCESS:
            return NO_PANEL_WORDS
        with self.lock:
            self.restarts_asked += 1
        if self.thread is None and self.state == OFF:
            self.start()
            with self.lock:
                self.restarts_done = self.restarts_asked
            return None
        self._ask("restart")
        return None

    def front(self) -> bool:
        """The panel asked to come to the front (`FRONT_SIGNAL`); False
        when no panel process runs to ask."""
        if self.mode != PROCESS or FRONT_SIGNAL is None:
            return False
        with self.lock:
            running = self.state == RUNNING
        if running:
            self._ask("front")
        return running

    def _ask(self, what: str) -> None:
        with self.lock:
            self.asked.append(what)
        self.wake.set()

    def tick(self, surface: Any = None, log: Callable[[str], None] | None = None) -> None:
        """Once a frame, on the frame thread: what the thread saw said on
        `surface`'s event feed and in `log` (the engine's stderr)."""
        events = self.events
        if not events:
            return
        say = getattr(getattr(surface, "watched", None), "say", None)
        out = log if log is not None else _stderr
        while events:
            e = events.popleft()
            if say is not None:
                say(e)
            out(f"{self.words}: {e['line']}")

    def read(self) -> dict[str, Any]:
        """Where the panel is and how it is: ``mode``; ``state`` (``off``,
        ``running``, ``waiting`` for a start after a crash, ``given_up``,
        ``closed``, ``stopped``); ``pid`` while one runs; ``starts``,
        ``restarts``; ``asked`` and ``answered``, the restarts asked for and
        those carried out, so an asker knows its own has been; ``line``, all
        of it in words; ``bad``, whether the line is a warning."""
        with self.lock:
            return {"mode": self.mode, "state": self.state if self.mode == PROCESS else self.mode,
                    "pid": self.pid, "starts": self.starts, "restarts": self.restarts,
                    "asked": self.restarts_asked, "answered": self.restarts_done,
                    "line": self._line(),
                    "bad": self.state in (WAITING, GIVEN_UP) or bool(self.error)}

    def _line(self) -> str:
        if self.error:
            return f"the watch on the {self.words} failed: {self.error}; it looks again every {LOOK_S} s"
        if self.mode == NONE:
            return NONE_WORDS
        again = f", started again {self.restarts} time{'s' if self.restarts != 1 else ''}" \
            if self.restarts else ""
        if self.state == RUNNING:
            return (f"its own process, pid {self.pid}, up {_ago(self.clock() - self.since)}"
                    f"{again}{f' (it last ended by {self.last})' if self.restarts else ''}")
        if self.state == WAITING:
            return (f"crashed ({self.last}{f'; {self.why}' if self.why else ''}); starting again "
                    f"in {max(self.due - self.clock(), 0.0):.1f} s{again}")
        if self.state == GIVEN_UP:
            return (f"crashed {len(self.crashes)} times in {self.cap[1]:.0f} s (last by {self.last}"
                    f"{f'; {self.why}' if self.why else ''}), so it is not started again: "
                    "`hyperspace panel restart` starts it")
        if self.state == CLOSED:
            return "closed at the panel; `hyperspace panel restart` opens it again"
        if self.state == STOPPED:
            return "stopped with the engine"
        return f"not started{f': {self.why}' if self.why else ''}"

    def going(self) -> None:
        """The process told to go, not waited for: `close` is to follow."""
        with self.lock:
            self.closing = True
        self.wake.set()

    def close(self) -> None:
        """At the engine's quit: the panel stopped (its pipe closed, then a
        signal only if it does not go) and the thread ended; waits for both."""
        self.going()
        thread = self.thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=sum(self.stop_s) + 1.0)
        elif thread is None:
            self._stop(STOPPED)

    def targets(self) -> list[tuple]:
        """The hot reloader's swap target: this watch."""
        return [(self, self.MODULE, "Watch")]

    # ---- the thread ----

    def _run(self) -> None:
        while True:
            try:
                if self.step():
                    return
                if self.error:
                    with self.lock:
                        self.error = ""
            except Exception as e:  # noqa: BLE001 — said on SYSTEM; the watch goes on looking
                with self.lock:
                    self.error = f"{type(e).__name__}: {e}"[:160]
            self.wake.wait(LOOK_S)
            self.wake.clear()

    def step(self) -> bool:
        """One look: what was asked done, an exit seen, a start that is due
        made. True once the watch has closed."""
        with self.lock:
            asked, self.asked = self.asked, []
            closing = self.closing
        if closing:
            self._stop(STOPPED)
            return True
        for what in asked:
            if what == "restart":
                self._stop(None)
                with self.lock:
                    self.crashes.clear()
                    self.why = ""
                    asked = self.restarts_asked
                self._spawn(STARTED)
                with self.lock:
                    self.restarts_done = asked
            elif what == "stop":
                self._stop(OFF)
                with self.lock:
                    self.crashes.clear()
                    self.why = ""
            elif what == "front" and self.proc is not None and FRONT_SIGNAL is not None:
                with contextlib.suppress(OSError):
                    self.kill(self.proc.pid, FRONT_SIGNAL)
        proc = self.proc
        if proc is not None:
            code = proc.poll()
            if code is not None:
                self._ended(proc, code)
        elif self.state == WAITING and self.clock() >= self.due:
            self._spawn(RESTARTED)
        return False

    def _spawn(self, said: str) -> None:
        n = self.starts + 1
        env = dict(os.environ if self.env is None else self.env, **{ID_ENV: str(n)})
        try:
            proc = self.spawn(self.command, stdin=subprocess.PIPE, env=env, start_new_session=True,
                              close_fds=True)
        except OSError as e:
            with self.lock:
                self.starts = n
                self.why = f"it would not start: {e}"
            self._crashed(f"{type(e).__name__}", None)
            return
        with self.lock:
            self.proc, self.pid, self.starts, self.since = proc, proc.pid, n, self.clock()
            self.state = RUNNING
            if said == RESTARTED:
                self.restarts += 1
            self.why = ""
        self._say(said, pid=proc.pid)

    def _ended(self, proc: Any, code: int) -> None:
        """The process ended unasked: closed (exit 0) or crashed."""
        _close_pipe(proc)
        with self.lock:
            self.proc, self.pid = None, None
            self.last = exit_words(code)
        if code == 0 and self.CLOSES:
            with self.lock:
                self.state = CLOSED
            self._say(CLOSED, pid=proc.pid, code=0)
            return
        self._say(EXITED, pid=proc.pid, code=code if code >= 0 else None,
                  signal=exit_words(code) if code < 0 else None)
        self._crashed(exit_words(code), proc.pid)

    def _crashed(self, how: str, pid: int | None) -> None:
        now = self.clock()
        n, within = self.cap
        with self.lock:
            self.last = how
            self.crashes.append(now)
            while self.crashes and now - self.crashes[0] > within:
                self.crashes.popleft()
            k = len(self.crashes)
            if k >= n:
                self.state = GIVEN_UP
            else:
                self.state = WAITING
                self.due = now + self.backoff[min(k, len(self.backoff)) - 1]
        if k >= n:
            self._say(GIVEN_UP, pid=pid)

    def _stop(self, said: str | None) -> None:
        """The process, if one runs, asked to go: its pipe closed, then
        SIGTERM, then SIGKILL, each after its wait; `said` the event, if any."""
        proc = self.proc
        if proc is not None:
            bye, term, last = self.stop_s
            _close_pipe(proc)
            for sig, within in ((None, bye), (signal.SIGTERM, term), (signal.SIGKILL, last)):
                if sig is not None:
                    with contextlib.suppress(OSError):
                        self.kill(proc.pid, sig)
                if _waited(proc, within):
                    break
            with self.lock:
                self.proc, self.pid = None, None
                self.last = exit_words(proc.returncode) if proc.returncode is not None else "not ended"
        with self.lock:
            if said is not None:
                self.state = said
        if said is not None and proc is not None:
            self._say(said, pid=proc.pid, code=proc.returncode)

    def _say(self, state: str, **what: Any) -> None:
        with self.lock:
            line = {STARTED: f"started, pid {what.get('pid')}",
                    RESTARTED: f"started again, pid {what.get('pid')} (the last ended by {self.last})",
                    EXITED: f"pid {what.get('pid')} crashed ({self.last})",
                    CLOSED: f"pid {what.get('pid')} closed at the panel; not started again",
                    OFF: f"pid {what.get('pid')} stopped ({self.last})",
                    STOPPED: f"pid {what.get('pid')} stopped with the engine ({self.last})",
                    }.get(state) or self._line()
        self.events.append({"kind": self.WHAT, "state": state, **what, "line": line})


def _waited(proc: Any, within: float) -> bool:
    try:
        proc.wait(timeout=within)
    except subprocess.TimeoutExpired:
        return False
    return True


def _close_pipe(proc: Any) -> None:
    pipe = getattr(proc, "stdin", None)
    if pipe is not None:
        with contextlib.suppress(OSError, ValueError):
            pipe.close()


def _stderr(line: str) -> None:
    print(line, file=sys.stderr, flush=True)
