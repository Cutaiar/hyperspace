"""The panel's functional suite: an engine of its own on a scratch home,
library and runtime folder, each script of `scripts/` driving a real panel
process against it, and a report of what passed and what failed.

    uv run python tools/panel_suite/run.py --out /tmp/panel-suite
    uv run python tools/panel_suite/run.py --out /tmp/panel-suite --only graph --only keys

``--os`` adds the scripts of `macos/`, which send real input through macOS
(macOS only, windows shown, Accessibility and Screen Recording needed).
``--show`` shows the windows; else they are never shown and take no focus.

It reads and writes nothing of this user's: ``HYPERSPACE_HOME`` and
``HYPERSPACE_ENGINE`` are folders it makes and removes, the engine reaches no
MIDI, HID or USB device, and publishes its pictures under its own names
(`engine.py`). The scripts refuse any engine but the one started here
(`kit.guard`). ``<out>/summary.json`` and ``summary.txt`` hold the checks;
the exit code is 1 with a failure, 2 when no engine would start."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import kit

from hyperspace import cli, daemon, machinestore, probe

HARNESS = ROOT / "tools" / "panel_harness.py"
SCRIPTS = HERE / "scripts"
SUITE = ("panes", "graph", "media", "keys", "patches")    # patches last: it writes the library
KILL = "kill"                        # the runner's own scenario: a supervised panel killed
PATCHES = {"base": "kinetic/kinetic-tunnel.json", "other": "kinetic/kinetic-comet.json"}
START_S, SCRIPT_S = 90.0, 420.0
BACK_S = 8.0                         # a killed panel says frames again within this


class Scratch:
    """The folders a run lives in, and what is in them before the engine starts."""

    def __init__(self) -> None:
        # short: the engine's ipc socket paths are in it
        self.root = Path(tempfile.mkdtemp(prefix="hs-"))
        self.home, self.engine = self.root / "h", self.root / "e"
        self.library, self.media = self.root / "lib", self.root / "media"
        for p in (self.home, self.library / "loadable" / "suite", self.media):
            p.mkdir(parents=True)
        self.engine.mkdir(mode=0o700)
        for name, source in PATCHES.items():
            doc = json.loads((ROOT / "loadable" / source).read_text())
            doc["name"] = name                  # a patch is listed by its own name, not its file's
            (self.library / "loadable" / "suite" / f"{name}.json").write_text(json.dumps(doc))
        machinestore.write(self.home, machinestore.LIBRARY, {"path": str(self.library)})
        machinestore.write(self.home, "dream", {"enabled": False})
        for name, colour in (("red", (220, 30, 30)), ("blue", (30, 60, 220)), ("green", (30, 200, 60))):
            im = Image.new("RGB", (320, 180), colour)
            im.paste((240, 240, 240), (40, 40, 160, 140))
            im.save(self.media / f"{name}.png")
        with wave.open(str(self.media / "track.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(48000)
            w.writeframes(bytes(2 * 96000))         # silence: two seconds of it
        self.token = uuid.uuid4().hex

    def env(self) -> dict[str, str]:
        return {**os.environ, "HYPERSPACE_HOME": str(self.home), daemon.ENV: str(self.engine),
                kit.TOKEN_ENV: self.token, "HYPERSPACE_SUITE_LIBRARY": str(self.library),
                "HYPERSPACE_SUITE_MEDIA": str(self.media), "PYTHONUNBUFFERED": "1",
                "PYTHONPATH": os.pathsep.join(p for p in (str(HERE), str(SCRIPTS), os.environ.get("PYTHONPATH")) if p)}

    def remove(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


class Engine:
    """An engine this run started: only this process's own child is ever stopped."""

    def __init__(self, scratch: Scratch, out: Path, *, show: bool, panel: str = "none"):
        self.scratch = scratch
        self.log = out / ("engine.log" if panel == "none" else "engine-supervised.log")
        flags = ["--engine", "--panel", panel]
        if panel != "none":
            flags += ["--laptop"]
        elif not show:
            flags += ["--no-window"]
        else:
            flags += ["--laptop"]
        if panel != "none" and not show:
            flags.insert(0, "--hidden-panel")
        self.out = self.log.open("w")
        self.proc = subprocess.Popen([sys.executable, str(HERE / "engine.py"), *flags], env=scratch.env(),
                                     stdin=subprocess.DEVNULL, stdout=self.out, stderr=subprocess.STDOUT,
                                     start_new_session=True)

    def wait(self) -> None:
        end = time.monotonic() + START_S
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                raise RuntimeError(f"the engine exited {self.proc.returncode}:\n{self.tail()}")
            got = daemon.owner(self.scratch.engine)
            if got is not None and got.get("pid") == self.proc.pid:
                (self.scratch.engine / kit.MARKER).write_text(
                    json.dumps({"pid": self.proc.pid, "token": self.scratch.token}))
                return
            time.sleep(0.2)
        raise RuntimeError(f"the engine did not serve in {START_S:.0f} s:\n{self.tail()}")

    def tail(self) -> str:
        return "\n".join(self.log.read_text(errors="replace").splitlines()[-40:])

    def stop(self) -> None:
        if self.proc.poll() is None:
            with contextlib.suppress(Exception):
                eng = cli.connect(self.scratch.engine)
                eng.ask({"op": "quit"})
                eng.close()
            try:
                self.proc.wait(20)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(10)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
        self.out.close()


def check(name: str, ok: bool, detail: Any = "") -> dict[str, Any]:
    return {"check": name, "ok": bool(ok), "detail": "" if ok else str(detail)[:600]}


def checks_of(report: dict[str, Any] | None, code: int | None) -> list[dict[str, Any]]:
    """A script's checks from its ``report.json``, with a failure of its own for
    a script that died, was cut short or checked nothing."""
    got = [n for n in (report or {}).get("notes", []) if "check" in n]
    if report is None:
        got.append(check("the script ran", False, f"no report (exit {code})"))
    elif report.get("error"):
        got.append(check("the script ran to its end", False, report["error"][-600:]))
    elif code != 0:
        got.append(check("the panel exited cleanly", False, f"exit {code}"))
    if not got:
        got.append(check("the script checked something", False, "no check was noted"))
    return got


def summary(results: dict[str, list[dict[str, Any]]]) -> tuple[str, int]:
    """The report in words and how many checks failed."""
    lines, failed, total = [], 0, 0
    for name, checks in results.items():
        bad = [c for c in checks if not c["ok"]]
        failed += len(bad)
        total += len(checks)
        lines.append(f"{name}: {len(checks) - len(bad)} passed, {len(bad)} failed")
        lines += [f"  FAIL {c['check']}: {c['detail']}" for c in bad]
    lines.append(f"total: {total - failed} passed, {failed} failed")
    return "\n".join(lines) + "\n", failed


def run_script(path: Path, scratch: Scratch, out: Path, *, show: bool) -> list[dict[str, Any]]:
    cmd = [sys.executable, str(HARNESS), str(path), "--out", str(out), "--dir", str(scratch.engine),
           *([] if show else ["--hidden"])]
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").unlink(missing_ok=True)
    with (out / "panel.log").open("w") as log:
        try:
            code: int | None = subprocess.run(cmd, env=scratch.env(), stdout=log, stderr=subprocess.STDOUT,
                                              timeout=SCRIPT_S, check=False).returncode
        except subprocess.TimeoutExpired:
            code = None
    try:
        report = json.loads((out / "report.json").read_text())
    except (OSError, ValueError):
        report = None
    return checks_of(report, code)


def _until(ok: Callable[[], Any], seconds: float) -> Any:
    end = time.monotonic() + seconds
    while True:
        try:
            got = ok()
        except Exception:  # noqa: BLE001 — the engine between two answers
            got = None
        if got or time.monotonic() > end:
            return got
        time.sleep(0.2)


def panels(eng: Any) -> dict[int, dict[str, Any]]:
    """The panel processes the engine hears from now, by pid."""
    return {p["pid"]: p for p in probe.panels(eng).get("panels", []) if p.get("pid")
            and p.get("heard_s") is not None and p["heard_s"] < 2.5}


def kill_scenario(scratch: Scratch, out: Path, *, show: bool) -> list[dict[str, Any]]:
    """A supervised panel killed while output 1 records: it is back, the engine
    carried on, and the recording is whole. Then a second panel beside it,
    killed, the first unharmed."""
    got: list[dict[str, Any]] = []
    engine = Engine(scratch, out, show=show, panel="process")
    second: subprocess.Popen | None = None
    try:
        engine.wait()
        eng = cli.connect(scratch.engine)
        first = _until(lambda: panels(eng), 30)
        got.append(check("the engine starts a panel process", first, engine.tail()))
        if not first:
            return got
        pid = next(iter(first))
        got.append(check("…which is its own process", pid != engine.proc.pid, pid))
        recording = subprocess.Popen(
            [sys.executable, str(HERE / "engine.py"), "record", "--format", "hd", "--for", "12s"],
            env=scratch.env(), stdout=(out / "record.log").open("w"), stderr=subprocess.STDOUT)
        time.sleep(4)
        os.kill(pid, signal.SIGKILL)        # a child of the engine started above
        t0 = time.monotonic()
        back = _until(lambda: [p for p in panels(eng) if p != pid], 30)
        took = time.monotonic() - t0
        got.append(check("a killed panel comes back", back, "no new panel in 30 s"))
        if back:
            got.append(check(f"…within {BACK_S:.0f} s", took <= BACK_S, f"{took:.1f} s"))
        got.append(check("the engine carried on", engine.proc.poll() is None, engine.tail()))
        code = recording.wait(60)
        got.append(check("the recording finishes", code == 0, (out / "record.log").read_text()[-500:]))
        got += _recording_checks(scratch, out)
        kept = _until(lambda: panels(eng), 10)
        how = ["-m", "hyperspace.panelmain"] if show else [str(HERE / "hidden_panel.py")]
        second = subprocess.Popen([sys.executable, *how, "--dir", str(scratch.engine), "--laptop"],
                                  env=scratch.env(), stdout=(out / "panel-2.log").open("w"),
                                  stderr=subprocess.STDOUT)
        two = _until(lambda: second.pid in panels(eng) and len(panels(eng)) >= 2, 30)
        got.append(check("a second panel joins", two, panels(eng)))
        second.kill()
        second.wait(10)
        time.sleep(3)
        got.append(check("killing it leaves the first drawing", kept and set(kept) <= set(panels(eng)),
                         (kept, panels(eng))))
        eng.close()
    except Exception as e:  # noqa: BLE001 — the report carries it
        got.append(check("the kill scenario ran", False, f"{type(e).__name__}: {e}"))
    finally:
        if second is not None and second.poll() is None:
            second.kill()
        engine.stop()
    return got


def _recording_checks(scratch: Scratch, out: Path) -> list[dict[str, Any]]:
    """The recording's frames counted (`tools/record_frames.py`); whether any is
    missing or repeated is checked on macOS alone, off it the software renderer
    repeats frames of its own."""
    files = sorted(scratch.root.rglob("*.mp4"))
    if not files:
        return [check("the recording is written", False, "no file under the scratch home")]
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "record_frames.py"), str(files[-1])],
                          capture_output=True, text=True, check=False, timeout=300)
    (out / "record-frames.txt").write_text(done.stdout + done.stderr)
    got = [check("the recording is written", True)]
    if sys.platform == "darwin":
        got.append(check("no frame of it is missing or repeated", done.returncode == 0, done.stdout[-500:]))
    return got


def another_engine() -> str:
    """Words when this user's own engine runs (its load would be measured with this run's), else ""."""
    pid = daemon.holder(Path(daemon.HOME).expanduser())
    return "" if pid is None else f"this user's engine runs (pid {pid})"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="The panel's functional suite.")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--only", action="append", choices=(*SUITE, KILL), help="these alone (repeat)")
    p.add_argument("--show", action="store_true", help="show the windows")
    p.add_argument("--os", action="store_true", help="also the macOS input scripts (implies --show)")
    p.add_argument("--keep", action="store_true", help="keep the scratch folders, and say where")
    p.add_argument("--beside", action="store_true",
                   help="run although this user's engine runs: the machine is then doing both")
    a = p.parse_args(argv)
    if a.os:
        from macos import os_input
        if why := os_input.preflight():
            print(f"panel suite: {why}", file=sys.stderr)
            return 3
        a.show = True
    if (why := another_engine()) and not a.beside:
        print(f"panel suite: {why}; stop it, or pass --beside", file=sys.stderr)
        return 2
    a.out.mkdir(parents=True, exist_ok=True)
    wanted = a.only or [*SUITE, KILL]
    scripts = [SCRIPTS / f"{n}.py" for n in SUITE if n in wanted]
    if a.os:
        scripts += sorted((HERE / "macos").glob("check_*.py"))
    def told_to_go(*_: Any) -> None:
        raise SystemExit(143)

    signal.signal(signal.SIGTERM, told_to_go)   # the engine has a session of its own: it is stopped here
    scratch = Scratch()
    results: dict[str, list[dict[str, Any]]] = {}
    try:
        if scripts:
            engine = Engine(scratch, a.out, show=a.show)
            try:
                engine.wait()
                os.environ["HYPERSPACE_SUITE_ENGINE_PID"] = str(engine.proc.pid)
                for path in scripts:
                    print(f"panel suite: {path.stem}", flush=True)
                    results[path.stem] = run_script(path, scratch, a.out / path.stem, show=a.show)
                    if engine.proc.poll() is not None:
                        results[path.stem].append(check("the engine survives it", False, engine.tail()))
                        break
                said = engine.log.read_text(errors="replace")
                results["engine"] = [check("the engine's log holds no traceback",
                                           "Traceback (most recent call last)" not in said, engine.tail())]
            finally:
                engine.stop()
        if KILL in wanted:
            print(f"panel suite: {KILL}", flush=True)
            results[KILL] = kill_scenario(scratch, a.out, show=a.show)
    except RuntimeError as e:
        print(f"panel suite: {e}", file=sys.stderr)
        return 2
    finally:
        if a.keep:
            print(f"panel suite: scratch kept in {scratch.root}")
        else:
            scratch.remove()
    words, failed = summary(results)
    (a.out / "summary.txt").write_text(words)
    (a.out / "summary.json").write_text(json.dumps(results, indent=1))
    print(words, end="")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
