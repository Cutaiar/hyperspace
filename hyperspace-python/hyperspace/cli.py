"""The command line: ``hyperspace`` with a verb is a client of this user's
engine (`daemon`); with none, or with the app's own flags, it is the app
(`app.run`), as it always was.

    hyperspace engine start                   # this user's engine, in the background, with its panel process
    hyperspace engine start --no-panel        # …with no panel (--no-window: no window, and no panel)
    hyperspace engine status                  # whether one runs: its pid, endpoint, clients, panel
    hyperspace engine stop                    # asked to quit; a signal only if it won't
    hyperspace panel restart                  # the engine's panel process, started again
    hyperspace load kinetic/kinetic-tunnel    # a loadable patch, by its library name
    hyperspace set kaleido.1.zoom 40%         # any param the API takes (40%: a norm)
    hyperspace record --format hd --for 30s   # output 1 to a file, waiting until it is saved
    hyperspace publish syphon on              # output 1 as a Syphon server (ndi likewise)
    hyperspace undo [--stack meta]            # one step back on the panel's deck (redo likewise)
    hyperspace probe frames|panels|passes|state|stages|activity|sample   # what the screen shows, as JSON (`probe`)
    hyperspace sources pair stage.local 482913   # this computer's controllers, Kinects and sound inputs
                                              # play the engine on another, which shows that code (SYSTEM)
    hyperspace sources run                    # …for as long as this runs (forget: no more)
    hyperspace panel                          # the control window, as a process of its own:
                                              # the engine's supervised one started again, if it has one

``sources`` is for a computer that runs no engine of its own: it is `computers`'s guest, and keeps
the programs that read its hardware running (`sourcewatch`). Each other verb says ``hello`` with the owner's token (`daemon.owner`), sends one
batch, prints the reply in the engine's own words and exits: 0 when it
landed, 1 when it was refused, 2 for a command line that does not read, 3
when no engine runs. A verb that waits (``record``) follows the event feed
until the event it waits for arrives.

The owner says hello in the ``panel`` role: loading, recording and
publishing are the panel's verbs. Only a reader of ``owner.json`` (mode
0600, in the engine's folder) holds that token; ``control.json``'s admits
the roles the control entry lists.

The wire client is loaded from its file (`surface/wire/client.py`), never
through the package, so the command line imports nothing of the engine's
and answers in a fraction of a second. ``panel`` is the exception: bare,
or with `panelmain`'s flags, it runs the panel's own process (`panelmain`),
unless the engine supervises a panel process of its own (``--panel
process``), which it then asks to start again, as ``panel restart`` does."""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import daemon

OK, REFUSED, USAGE, NO_ENGINE = 0, 1, 2, 3
VERBS = ("engine", "sources", "load", "record", "publish", "set", "undo", "redo", "probe", "panel")
NAME = "cli"                # the client name the command line says hello as
ROLE = "panel"
LOADABLE = "loadable"       # the library's group of loadable patches
RECORD_ON = "record.on"
START_S = 120.0             # how long `engine start` waits for the engine to serve
ASK_S = 10.0                # how long a request waits for its answer
QUIT_S = 30.0               # how long `engine stop` waits for a quit it asked for
SIGNAL_S = 10.0             # …and for a quit a signal asked for
RECORD_START_S = 10.0       # how long `record` waits for the recorder to start
WARM_S = 90.0               # …and, beside that, for its encoder's first load (`media.live.WARM_S`)
RECORD_SAVE_S = 120.0       # …and for its file to be finished
PANEL_S = 15.0              # how long `panel restart` waits for the panel to run again
PANEL_LOOK_S = 0.2          # …asking this often
LOG_TAIL = 20               # lines of the log said when the engine would not start

WIRE = Path(__file__).resolve().parent / "surface" / "wire" / "client.py"
WIRE_NAME = "hyperspace_wire_client"


class Unreachable(Exception):
    """No engine runs, or it does not answer: the words say which."""

    def __init__(self, words: str, code: int = NO_ENGINE):
        super().__init__(words)
        self.words, self.code = words, code


def wire() -> Any:
    """The wire client (`surface/wire/client.py`), loaded from its file."""
    mod = sys.modules.get(WIRE_NAME)
    if mod is None:
        spec = importlib.util.spec_from_file_location(WIRE_NAME, WIRE)
        if spec is None or spec.loader is None:
            raise ImportError(f"no wire client at {WIRE}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[WIRE_NAME] = mod
        spec.loader.exec_module(mod)
    return mod


def _say(words: str) -> None:
    print(words, flush=True)


def _err(words: str) -> None:
    print(words, file=sys.stderr, flush=True)


# ---- the engine's process ----

def launcher() -> list[str]:
    """How the engine is started: this interpreter running the ``hyperspace``
    console script beside it; else the entry point by import, which the
    engine's own restart runs again as it was given (`app._command_line`)."""
    script = Path(sys.executable).parent / "hyperspace"
    if script.is_file():
        return [sys.executable, str(script)]
    return [sys.executable, "-c", "from hyperspace.cli import run; run()"]


def _tail(path: Path, n: int = LOG_TAIL) -> str:
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-n:])


def connect(base: Path | None = None, timeout: float = ASK_S) -> Any:
    """A session with the engine as its owner, or `Unreachable`."""
    w = wire()
    pid = daemon.holder(base)
    if pid is None:
        raise Unreachable("no engine runs: `hyperspace engine start` starts one (an app started with "
                          "--panel none and no --engine cannot be reached from here)")
    found = daemon.owner(base)
    if found is None or found.get("pid") != pid:
        raise Unreachable(f"the engine (pid {pid}) serves no control yet: it may be starting; "
                          f"its log is {daemon.log_path(base)}", REFUSED)
    try:
        return w.Engine(found, name=NAME, role=ROLE, refuse_questions=True, read=False,
                        timeout=timeout)
    except w.EngineError as e:
        raise Unreachable(f"the engine (pid {pid}) did not take the hello: {e.words}", REFUSED) from None


def start(base: Path, no_window: bool, wait: float = START_S, panel: str | None = None) -> int:
    pid = daemon.holder(base)
    if pid is not None:
        _err(daemon.TAKEN_WORDS.format(pid=pid))
        return REFUSED
    if not base.exists():
        base.mkdir(parents=True, mode=0o700)
    log = daemon.log_path(base)
    cmd = [*launcher(), "--engine", *(["--no-window"] if no_window else []),
           *(["--panel", panel] if panel is not None else [])]
    env = dict(os.environ, **{daemon.ENV: str(base), "PYTHONUNBUFFERED": "1"})
    with os.fdopen(os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                start_new_session=True, close_fds=True, env=env)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        code = proc.poll()
        if code is not None:
            _err(f"the engine did not start (it exited {code}); its log, {log}, ends:\n{_tail(log)}")
            return REFUSED
        found = daemon.owner(base)
        if found is not None and found.get("pid") == proc.pid:
            _say(f"the engine runs (pid {proc.pid}){', no window shown' if no_window else ''}; "
                 f"control at {found.get('cmd')}; its log is {log}")
            return OK
        time.sleep(0.1)
    _err(f"the engine (pid {proc.pid}) did not serve control in {wait:.0f} s; it may still be "
         f"starting: `hyperspace engine status`; its log is {log}")
    return REFUSED


def _gone(pid: int, base: Path, within: float) -> bool:
    end = time.monotonic() + within
    while time.monotonic() < end:
        if daemon.holder(base) is None and not daemon.alive(pid):
            return True
        time.sleep(0.1)
    return False


def stop(base: Path) -> int:
    pid = daemon.holder(base)
    if pid is None:
        _say("no engine runs")
        return OK
    asked = ""
    try:
        eng = connect(base, timeout=5.0)
    except Unreachable as e:
        asked = e.words
    else:
        try:
            eng.ask({"op": "quit"})
        except wire().EngineError as e:
            asked = f"{e.code}: {e.words}"
        finally:
            with contextlib.suppress(Exception):
                eng.close()
    if not asked and _gone(pid, base, QUIT_S):
        _say(f"the engine (pid {pid}) has stopped")
        return OK
    if pid <= 0:
        _err(f"the engine did not stop ({asked or 'it did not quit in time'}), and its lock names "
             "no pid to signal")
        return REFUSED
    why = asked or f"it did not quit in {QUIT_S:.0f} s"
    for sig, within in ((signal.SIGINT, SIGNAL_S), (signal.SIGKILL, SIGNAL_S)):
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, sig)
        if _gone(pid, base, within):
            left = daemon.leftovers(pid, base)
            _say(f"the engine (pid {pid}) has stopped, by {sig.name} ({why})"
                 + (f"; removed what it left: {', '.join(p.name for p in left)}" if left else ""))
            return OK
    _err(f"the engine (pid {pid}) did not stop, even by SIGKILL")
    return REFUSED


def status(base: Path) -> int:
    pid = daemon.holder(base)
    if pid is None:
        _say("no engine runs")
        return NO_ENGINE
    found = daemon.owner(base) or {}
    _say(f"the engine runs: pid {pid}")
    _say(f"control: {found.get('cmd', 'none yet')}")
    _say(f"log: {daemon.log_path(base)}")
    try:
        eng = connect(base)
    except Unreachable as e:
        _err(e.words)
        return e.code
    try:
        clients = [c for c in (eng.snapshot().get("clients") or []) if c.get("id") != eng.id]
        panel = panel_line(eng)
    except wire().EngineError as e:
        _err(f"the engine did not say who is connected: {e.words}")
        return REFUSED
    finally:
        with contextlib.suppress(Exception):
            eng.close()
    _say(f"clients: {len(clients)}")
    for c in clients:
        _say(f"  {c.get('id')} ({c.get('role')}) on {c.get('deck')}")
    _say(f"panel: {panel}")
    return OK


def panel_line(eng: Any) -> str:
    """The engine's panel in its words (the ``panel`` op), or the engine's
    words why it says none."""
    try:
        return str(eng.ask({"op": "panel"})["panel"].get("line", ""))
    except wire().EngineError as e:
        return e.words


def panel_restart(eng: Any, wait: float = PANEL_S) -> int:
    """The engine's panel process started again (the ``panel`` op's
    ``restart``), then waited for until the engine says it carried this
    restart out (its ``answered`` reaches the ``asked`` it answered with)."""
    w = wire()
    try:
        mine = int(eng.ask({"op": "panel", "do": "restart"})["panel"].get("asked", 0))
    except w.EngineError as e:
        _err(f"refused ({e.code}): {e.words}")
        return REFUSED
    end = time.monotonic() + wait
    got: dict[str, Any] = {}
    while time.monotonic() < end:
        got = eng.ask({"op": "panel"})["panel"]
        if int(got.get("answered", 0)) >= mine:
            if got.get("state") == "running":
                _say(f"panel: {got.get('line', '')}")
                return OK
            break                       # started for this restart, and already gone again
        time.sleep(PANEL_LOOK_S)
    _err(f"the panel did not start again: {got.get('line', 'no answer')}")
    return REFUSED


def supervises(eng: Any) -> bool:
    """Whether the engine supervises a panel process of its own (``--panel process``)."""
    try:
        return eng.ask({"op": "panel"})["panel"].get("mode") == "process"
    except wire().EngineError:
        return False


def panel(rest: list[str]) -> int:
    """``hyperspace panel``: with ``restart``, the engine's panel process
    started again; otherwise the engine's supervised panel started again
    when it has one, else a panel process of its own here (`panelmain`,
    with `rest` its flags)."""
    if rest[:1] == ["restart"]:
        if rest[1:]:
            _err(f"panel restart takes no arguments, not {' '.join(rest[1:])!r}")
            return USAGE
        try:
            eng = connect(daemon.folder())
        except Unreachable as e:
            _err(e.words)
            return e.code
        try:
            return panel_restart(eng)
        finally:
            with contextlib.suppress(Exception):
                eng.close()
    if not rest:
        with contextlib.suppress(Unreachable):
            eng = connect(daemon.folder())
            try:
                if supervises(eng):
                    return panel_restart(eng)
            finally:
                with contextlib.suppress(Exception):
                    eng.close()
    from .panelmain import main as panel_main
    return panel_main(rest)


# ---- the verbs ----

def value_args(raw: str, form: str | None = None) -> dict[str, Any]:
    """What ``set`` takes for `raw` as the command line wrote it: ``40%`` a
    norm, ``on``/``off`` a toggle, a number the param's own units, anything
    else a choice by name; `form` (``norm``, ``value``, ``choice``, ``on``,
    ``text``) says which instead. Raises ValueError in words."""
    t = raw.strip()
    if form in (None, "norm") and t.endswith("%"):
        return {"norm": float(t[:-1]) / 100.0}
    if form == "norm":
        return {"norm": float(t)}
    low = t.lower()
    if form in (None, "on") and low in ("on", "true", "yes", "off", "false", "no"):
        return {"on": low in ("on", "true", "yes")}
    if form == "on":
        raise ValueError(f"a toggle is on or off, not {raw!r}")
    if form in (None, "value"):
        try:
            return {"value": float(t)}
        except ValueError:
            if form == "value":
                raise ValueError(f"a value is a number, not {raw!r}") from None
    if form == "text":
        return {"text": raw}
    return {"choice": t}


def seconds(raw: str) -> float:
    """``30s``, ``2m``, ``1h``, ``500ms`` or a bare number of seconds."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(ms|s|m|h)?\s*", raw)
    if m is None:
        raise argparse.ArgumentTypeError(f"a duration is like 30s, 2m or 1h, not {raw!r}")
    k = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}[m.group(2) or "s"]
    return float(m.group(1)) * k


def _batch(eng: Any, commands: list[dict[str, Any]], label: str) -> Any:
    """`commands` sent as one batch, the reply returned; a refusal is said."""
    r = eng.batch(commands, label=label, epoch=None)
    if not r.ok:
        ref = r.refusal
        _err(f"refused ({ref.code}): {ref.words}" if ref is not None else "refused")
    return r


def _landed(r: Any) -> dict[str, Any]:
    return r.results[0] if r.results and isinstance(r.results[0], dict) else {}


def do_set(eng: Any, pid: str, raw: str, form: str | None) -> int:
    w = wire()
    try:
        args = value_args(raw, form)
    except ValueError as e:
        _err(str(e))
        return USAGE
    r = _batch(eng, [w.command("set", pid, **args)], f"set {pid}")
    if not r.ok:
        return REFUSED
    got = _landed(r)
    _say(f"{got.get('id', pid)} = {got.get('text', raw)}")
    return OK


def do_load(eng: Any, name: str, air: bool) -> int:
    """`name` loaded onto the deck off air, as a pad loads it; with `air`, onto
    this session's deck even while it is on air. Says the deck it landed on,
    as the engine names it."""
    w = wire()
    where = {"air": True} if air else {"off_air": True}
    r = _batch(eng, [w.command("load", LOADABLE, name=name, **where)], f"load {name}")
    if not r.ok:
        return REFUSED
    deck = _landed(r).get("deck")
    _say(f"loaded {name} on {deck}" if deck else f"loaded {name} {'on air' if air else 'off air'}")
    return OK


def do_step(eng: Any, back: bool, stack: str) -> int:
    """One step back (or, with `back` false, forward again) on `stack`, as the engine says it."""
    w = wire()
    r = _batch(eng, [w.command("undo" if back else "redo", stack=stack)], "undo" if back else "redo")
    if not r.ok:
        return REFUSED
    got = _landed(r)
    if not got.get("done"):
        _say(str(got.get("said") or f"nothing to {'undo' if back else 'redo'}"))
        return REFUSED
    _say(str(got.get("said") or got.get("step") or ("undone" if back else "redone")))
    return OK


def do_probe(eng: Any, args: argparse.Namespace) -> int:
    """``probe frames|panels|passes|state|stages|activity``: the JSON on stdout, the probe's words
    on stderr when it could not be answered."""
    from . import probe
    try:
        if args.what == "frames":
            doc = probe.frames(eng, args.seconds)
        elif args.what == "panels":
            doc = probe.panels(eng)
        elif args.what == "passes":
            doc = probe.passes(eng, args.top)
        elif args.what == "state":
            doc = probe.state(eng)
        elif args.what == "stages":
            doc = probe.stages(eng)
        else:
            doc = probe.activity(eng, args.seconds)
    except probe.ProbeError as e:
        _err(str(e))
        return REFUSED
    _say(json.dumps(doc, indent=2))
    return OK


def do_sample(args: argparse.Namespace, base: Path) -> int:
    """``probe sample``: the main thread's self time, the engine's or with ``--panel`` a
    panel process's, as JSON."""
    from . import probe, probe_sample
    pid = args.pid
    of = "panel" if args.panel is not None else None if args.pid is not None or args.from_file else "engine"
    try:
        if args.panel is not None and not args.from_file:   # a saved report needs no engine
            eng = connect(base)
            try:
                pid, of = probe.panel_pid(eng, args.panel), "panel"
            finally:
                with contextlib.suppress(Exception):
                    eng.close()
        doc = {"of": of, **probe_sample.probe(pid, args.seconds, args.interval_ms, args.thread, args.top,
                                              args.from_file, base)}
    except (probe.ProbeError, Unreachable) as e:
        _err(str(e))
        return getattr(e, "code", REFUSED)
    except (OSError, ValueError) as e:
        _err(str(e))
        return NO_ENGINE if "no engine" in str(e) else REFUSED
    _say(json.dumps(doc, indent=2))
    return OK


def do_publish(eng: Any, kind: str, on: bool, output: int) -> int:
    w = wire()  # DEBT: cli-publish-unconfirmed
    verb = {"syphon": "send_syphon", "ndi": "send_ndi"}[kind]
    r = _batch(eng, [w.command(verb, str(output), on=on)], f"publish {kind} {'on' if on else 'off'}")
    if not r.ok:
        return REFUSED
    name = _landed(r).get("name", "")
    words = "Syphon" if kind == "syphon" else "NDI"
    _say(f"output {output} publishes over {words} as {name!r}" if name
         else f"output {output} publishes nothing over {words}")
    return OK


def _recorder_event(eng: Any, want, within: float) -> dict[str, Any] | None:
    """The first ``recorder`` event that `want` takes, within `within` s."""
    end = time.monotonic() + within
    while (left := end - time.monotonic()) > 0:
        for e in eng.poll(min(left, 0.5)):
            if e.get("kind") == "recorder" and want(e):
                return e
    return None


def _recording(snap: dict[str, Any]) -> bool:
    """Whether the snapshot says ``record.on`` is on: someone is recording."""
    values = snap.get("values") or {}
    cols = values.get("columns") or []
    for row in values.get("rows") or []:
        got = dict(zip(cols, row, strict=False))
        if got.get("id") == RECORD_ON:
            return bool(got.get("base"))
    return False


def do_record(eng: Any, preset: str | None, sound: str | None, length: float | None) -> int:
    """Output 1 recorded for `length` s (None: until Ctrl-C), then its file
    waited for, by its name: another recording's file finishing meanwhile is
    not this one's. A Ctrl-C at any wait stops the recording this started; a
    recording already running is someone else's, and refused."""
    w = wire()
    if preset is not None or sound is not None:
        args = {k: v for k, v in (("preset", preset), ("audio", sound)) if v is not None}
        if not _batch(eng, [w.command("record_as", **args)], "record as").ok:
            return REFUSED
    if _recording(eng.snapshot()):               # and the event feed goes on from here
        _err("output 1 is being recorded already: stop that recording first")
        return REFUSED
    if not _batch(eng, [w.command("set", RECORD_ON, on=True)], "record").ok:
        return REFUSED

    def stop() -> bool:
        return _batch(eng, [w.command("set", RECORD_ON, on=False)], "record").ok

    try:   # on and taking frames: a recording whose encoder still loads says `starting` first
        began = _recorder_event(eng, lambda e: bool((e.get("on") and not e.get("starting")) or e.get("error")),
                               RECORD_START_S + WARM_S)
    except KeyboardInterrupt:
        stop()
        _err("stopped before the recorder started")
        return REFUSED
    if began is None or not began.get("on"):
        stop()
        _err(f"the recorder did not start: {began.get('line')}" if began is not None
             else f"the recorder did not start in {RECORD_START_S:.0f} s")
        return REFUSED
    mine = str(began.get("file", ""))

    def finished(e: dict[str, Any]) -> bool:
        return mine in (e.get("done") or ())

    _say(f"recording output 1{f' for {length:g} s' if length is not None else ', until Ctrl-C'}")
    end = None if length is None else time.monotonic() + length
    stopped = None
    try:
        while end is None or time.monotonic() < end:
            left = 0.5 if end is None else min(0.5, max(end - time.monotonic(), 0.0))
            for e in eng.poll(left):
                if e.get("kind") == "recorder" and not e.get("on"):
                    stopped = e
            if stopped is not None:
                break
    except KeyboardInterrupt:
        pass
    if stopped is None and not stop():
        return REFUSED
    try:
        saved = (stopped if stopped is not None and finished(stopped)
                 else _recorder_event(eng, finished, RECORD_SAVE_S))
    except KeyboardInterrupt:
        _err("not waiting: the engine finishes the file in its record folder")
        return REFUSED
    if saved is None:
        _err(f"the recording was not finished in {RECORD_SAVE_S:.0f} s")
        return REFUSED
    line = str(saved.get("line", ""))
    if line == "nothing recorded":
        _err(f"the recording failed: {line}")
        return REFUSED
    if mine not in line:                 # another file finished in the same frame: its line
        _say(f"saved {mine}")
        return OK
    if line.startswith("error"):
        _err(f"the recording failed: {line}")
        return REFUSED
    _say(line)
    return OK


# ---- this computer's hardware, for an engine on another ----

def sources(args: argparse.Namespace, base: Path, over: threading.Event | None = None) -> int:
    """``hyperspace sources``; `run` goes on until Ctrl-C, or `over`."""
    from . import computers
    from .library import ensure_home
    home = ensure_home()
    if args.what == "pair":
        try:
            at = computers.pair_with(home, args.host, args.code)
        except (RuntimeError, OSError) as e:
            _err(f"not paired: {e}")
            return REFUSED
        _say(f"paired with {at.name}: `hyperspace sources run` plays it from here")
        return OK
    at = computers.engine(home)
    if at is None:
        _err("this computer is paired with no other: press Pair a computer on the engine's SYSTEM page, then "
             "`hyperspace sources pair <that computer> <code>`")
        return REFUSED
    if args.what == "forget":
        computers.leave(home)
        _say(f"this computer's sources go to {at.name} no more (forget this one there too)")
        return OK
    if (pid := daemon.holder(base)) is not None:
        _err(f"an engine runs on this computer (pid {pid}) and reads its hardware itself: stop that first")
        return REFUSED
    from . import sourcewatch
    w, over = sourcewatch.Watches(tuple(p for p in sourcewatch.PROGRAMS if p.afar)), over or threading.Event()
    w.follow(sourcewatch.Afar(home))
    _say(f"playing {at.name} ({at.host}) from here, until Ctrl-C")
    try:
        while not over.wait(0.1):
            w.tick()
    except KeyboardInterrupt:
        pass
    w.close()
    w.tick()
    return OK


# ---- the command line ----

def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hyperspace", description=(
        "Hyperspace from the command line: a client of this user's engine. With no verb, the app."))
    verbs = p.add_subparsers(dest="verb", required=True)
    e = verbs.add_parser("engine", help="start, stop or ask after this user's engine")
    ev = e.add_subparsers(dest="what", required=True)
    s = ev.add_parser("start", help="start the engine in the background, one per user")
    s.add_argument("--no-window", action="store_true",
                   help="open no window to see: output 1 is drawn all the same, for a recording or "
                        "a publisher")
    s.add_argument("--wait", type=float, default=START_S, metavar="S",
                   help=f"how long to wait for it to serve (default {START_S:.0f} s)")
    from .panelwatch import flags  # (here: the verbs that need no engine import none of it)

    flags(s)
    ev.add_parser("stop", help="ask the engine to quit; a signal only if it does not")
    ev.add_parser("status", help="whether an engine runs: its pid, its endpoint, its clients, "
                                 "its panel")
    so = verbs.add_parser("sources", help="play the engine on another computer with what is plugged into this one")
    sv = so.add_subparsers(dest="what", required=True)
    sp = sv.add_parser("pair", help="pair with the engine that shows a code (SYSTEM, Pair a computer)")
    sp.add_argument("host", help="the computer it runs on: stage.local, or its address")
    sp.add_argument("code", help="the code it shows")
    sv.add_parser("run", help="read this computer's controllers, Kinects and sound inputs for it, until Ctrl-C")
    sv.add_parser("forget", help="play it no more")
    lo = verbs.add_parser("load", help="load a loadable patch, by its library name")
    lo.add_argument("name", help="its name in the library, folders and all: kinetic/kinetic-tunnel")
    lo.add_argument("--air", action="store_true",
                    help="onto the deck on air, replacing the look the room sees (default: the "
                         "deck off air, as a pad loads it)")
    st = verbs.add_parser("set", help="set a param: 40%% a norm, on/off a toggle, a number its "
                                      "own units, a word a choice")
    st.add_argument("id", help="the param's id: kaleido.1.zoom")
    st.add_argument("value", help="40%%, 0.4, on, a choice's name")
    st.add_argument("--as", dest="form", choices=("norm", "value", "choice", "on", "text"),
                    help="read the value as this, whatever it looks like")
    r = verbs.add_parser("record", help="record output 1 to a file")
    r.add_argument("--format", dest="preset", metavar="FORMAT",
                   help="the recording's format: reel or hd")
    r.add_argument("--sound", help="the recording's sound, as the panel names it")
    r.add_argument("--for", dest="length", type=seconds, metavar="DURATION",
                   help="how long: 30s, 2m, 1h (default: until Ctrl-C)")
    for name, words in (("undo", "one step back"), ("redo", "the step an undo took, landed again")):
        u = verbs.add_parser(name, help=f"{words} on the panel's deck (the engine's own stack, "
                                        "as the status line's undo says it)")
        u.add_argument("--stack", choices=("deck", "meta"), default="deck",
                       help="the deck's stack or the meta controller's (default deck)")
    pr = verbs.add_parser("probe", help="read what the screen shows as JSON: the engine's frame "
                                        "times and each panel's, GPU cost per node, the state, where "
                                        "a main thread waits",
                         epilog="An app started with --panel none and no --engine cannot be probed. A "
                                "panel is a row of `probe panels`.")
    pv = pr.add_subparsers(dest="what", required=True)
    pf = pv.add_parser("frames", help="the engine's frame time, and each panel process's under `panels`: now and over the last seconds: mean, p50, p99, "
                                      "max, frames over 16.7 / 20 / 33.4 ms, the loop's Hz")
    pf.add_argument("--seconds", type=float, default=10.0, metavar="S",
                    help="the window, at most the 10 s the ring keeps (default 10)")
    pv.add_parser("panels", help="each panel process's own frames: its frame times, the parts of a frame, its "
                                 "worst hitches and what took them, its stalest read, how long ago it was heard")
    pp = pv.add_parser("passes", help="GPU ms of each render node, dearest first, as SYSTEM lists them")
    pp.add_argument("--top", type=int, default=10, metavar="N", help="nodes a deck (default 10)")
    pv.add_parser("state", help="each deck's patch, the devices, the desk's last presses, undo "
                                "depth, the status line, people found, analyzer levels")
    pv.add_parser("stages", help="each stage of the engine's frame against its budget (p50, p99, "
                                 "worst), the pressure, the newest hitches and the deferred GPU work")
    pa = pv.add_parser("activity", help="wait, then say which params' bases moved and which "
                                        "desk controls were pressed in that time")
    pa.add_argument("--seconds", type=float, default=5.0, metavar="S", help="how long to watch (default 5)")
    ps = pv.add_parser("sample", help="where the engine's main thread, or a panel process's, spends its "
                                      "time: macOS's `sample`, summarised as self time in buckets")
    who = ps.add_mutually_exclusive_group()
    who.add_argument("--pid", type=int, help="the process (default: this user's engine)")
    who.add_argument("--panel", nargs="?", const="", metavar="ID",
                     help="the panel's process: the one the engine supervises, or the one whose id "
                          "`probe panels` lists")
    ps.add_argument("--seconds", type=float, default=3.0, metavar="S",
                    help="how long to sample, whole seconds (default 3)")
    ps.add_argument("--interval-ms", type=int, default=10, metavar="MS", help="between samples (default 10)")
    ps.add_argument("--thread", default="main", metavar="NAME",
                    help="`main`, or a word of a thread's name in the report (default main)")
    ps.add_argument("--top", type=int, default=15, metavar="N", help="buckets and frames listed (default 15)")
    ps.add_argument("--from-file", metavar="REPORT", help="summarise a saved `sample` report instead of sampling")
    pu = verbs.add_parser("publish", help="publish an output over Syphon or NDI, or stop")
    pu.add_argument("kind", choices=("syphon", "ndi"))
    pu.add_argument("state", choices=("on", "off"))
    pu.add_argument("--output", type=int, default=1, metavar="N", help="which output (default 1)")
    verbs.add_parser("panel", add_help=False,
                     help="the control window as a process of its own, on this user's engine "
                          "(`hyperspace panel -h`); `panel restart` starts the engine's "
                          "supervised one again")
    return p


def main(argv: list[str]) -> int:
    """`argv` (the words after ``hyperspace``) carried out; the exit code."""
    if argv[:1] == ["panel"]:
        return panel(argv[1:])
    args = parser().parse_args(argv)
    base = daemon.folder()
    if args.verb == "engine":
        if args.what == "start":
            return start(base, args.no_window, args.wait, args.panel)
        return stop(base) if args.what == "stop" else status(base)
    if args.verb == "sources":
        return sources(args, base)
    if args.verb == "probe" and args.what == "sample":
        return do_sample(args, base)
    try:
        eng = connect(base)
    except Unreachable as e:
        _err(e.words)
        return e.code
    try:
        if args.verb == "probe":
            return do_probe(eng, args)
        if args.verb in ("undo", "redo"):
            return do_step(eng, args.verb == "undo", args.stack)
        if args.verb == "set":
            return do_set(eng, args.id, args.value, args.form)
        if args.verb == "load":
            return do_load(eng, args.name, args.air)
        if args.verb == "publish":
            return do_publish(eng, args.kind, args.state == "on", args.output)
        return do_record(eng, args.preset, args.sound, args.length)
    except wire().EngineError as e:
        _err(f"the engine did not answer: {e.words}")
        return REFUSED
    finally:
        with contextlib.suppress(Exception):
            eng.close()


def run() -> None:
    """The console entry point: a verb is the command line's, anything else the app's."""
    argv = sys.argv[1:]
    if argv[:1] == ["panel"] and argv[1:2] != ["restart"]:
        from . import macapp
        macapp.enter(macapp.PANEL)
    if not argv or argv[0] not in VERBS:
        from .app import run as app_run
        app_run()
        return
    sys.exit(main(argv))
