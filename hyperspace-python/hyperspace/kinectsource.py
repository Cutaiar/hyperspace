"""The source of this computer's Kinects: a program of its own that holds the sensors, through
libfreenect (`kinectwire`) and libfreenect2 (`kinect2wire`), and speaks only the channel. So a
library that crashes takes no frame of the engine's with it, and a sensor need not be plugged into
the engine's computer.

    python -m hyperspace.kinectsource --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). Every sensor on the USB bus is offered
as a source: ``kinect:<its place>``, and ``kinect2:<its serial>`` (``kinect2:#<its place>`` where it
gives none; one just plugged back in gives none for a moment, so once a serial was read a sensor
with none waits for the next look). An Xbox One Kinect's adaptor with no sensor behind it is
``kinect2:adaptor``, a source with no ports, for the engine to say so.

**A sensor** (`SensorSource`) declares:

- ``settings`` (out): JSON, ``{"ask", "open", "options"}``: open it with these options
  (`kinectspec.Options`, `kinect2spec.Options`), or let it go. ``ask`` names the asking, and is in
  everything said of it.
- ``request`` (out): JSON, ``{"ask", "kind", "value"}``, one of the sensor's requests.
- ``state``: JSON, ``opening``, ``error`` in words, and its ``focal`` length. A sensor that fails is
  closed, and opened again when it is asked for again.
- ``answer``: what came of each request, in order: ``said`` is why not, "" where it was done.
- ``info``: what its telemetry is made of (`Sensor.info`), a few times a second.
- ``depth``, ``color`` and ``ir``: pictures, as the sensor makes them. Those of one frame are made at
  one time, the depth sent last.

Imports nothing of the engine's: `channelnative`, `usbbus` and the sensors' own modules."""

from __future__ import annotations

import contextlib
import json
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from . import kinect2spec, kinectspec, usbbus
from .channelnative import MESSAGE, SAID, Source
from .kinectspec import Fault

LOOK_S = 2.0            # how often the USB bus is looked at
REST_S = 0.02           # how often a sensor that is not open looks for what the engine asks
INFO_S = 0.25           # what the telemetry is made of is said this often at most
AT_ONCE = 8             # requests served between two reads: the sensor's events keep being pumped
ADAPTOR = "kinect2:adaptor"


def _sensor(kind: str) -> tuple[Callable[[Any], Any], type]:
    """The class that holds a sensor of `kind`, and its options."""
    if kind == "kinect":
        from .kinectwire import Sensor
        return Sensor, kinectspec.Options
    from .kinect2wire import Sensor as Sensor2
    return Sensor2, kinect2spec.Options


def offered(units: list[Any], serials: set[str]) -> list[str]:
    """The sources `units` (`usbbus.units`) are. `serials`: those read before, added to."""
    out, places, adaptor = [], {"kinect": 0, "kinect2": 0}, False
    for dev in units:
        vid, pid = int(dev.idVendor), int(dev.idProduct)
        if vid != kinectspec.USB_VENDOR:
            continue
        adaptor = adaptor or pid == kinectspec.USB_ONE_ADAPTOR
        if pid == kinectspec.USB_CAMERA:
            out.append(f"kinect:{places['kinect']}")
            places["kinect"] += 1
        elif pid in (kinectspec.USB_ONE, kinectspec.USB_ONE_WINDOWS):
            if said := usbbus.serial(dev):
                serials.add(said)
                out.append(f"kinect2:{said}")
            elif not serials:
                out.append(f"kinect2:#{places['kinect2']}")
            places["kinect2"] += 1
    return [*out, ADAPTOR] if adaptor and not places["kinect2"] else out


class SensorSource:
    """One sensor as a source over `link` (`channelnative.Source`, or what stands in for one), on a
    thread of its own. `make` and `options` are the sensor's (`_sensor`)."""

    def __init__(self, link: Any, kind: str, *, make: Callable[[Any], Any] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.link, self.clock = link, clock
        cls, self.options = _sensor(kind)
        self.make = make or cls
        spec: Any = kinectspec if kind == "kinect" else kinect2spec
        w, h = spec.W, spec.H
        self._settings = link.port("settings", MESSAGE, out=True)
        self._request = link.port("request", MESSAGE, out=True)
        self._state, self._answer, self._info = (link.port(n, MESSAGE) for n in ("state", "answer", "info"))
        self._depth = link.picture_port("depth", (h, w), np.uint16)
        self._color = link.picture_port("color", (h, w, 3), np.uint8)
        self._ir = link.picture_port("ir", (getattr(spec, "IR_H", h), w), np.uint8)
        self.sensor: Any = None
        self.ask = ""
        self._next: dict[str, Any] | None = None        # what was asked and is not done yet
        self._requests: deque[dict[str, Any]] = deque()
        self._shown: Any = None                         # the video picture sent last
        self._told = float("-inf")
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> SensorSource:
        self._thread = threading.Thread(target=self._run, name="kinect", daemon=True)
        self._thread.start()
        return self

    def close(self) -> None:
        """The sensor let go and the connection closed; waits for both. A sensor left streaming may
        need its power pulled."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        self.link.close()

    def _run(self) -> None:
        while not self._stop.is_set():
            if not self.step():
                self._stop.wait(REST_S)
        self._shut()

    def step(self) -> bool:
        """What the engine asked done, and one read of the sensor; False while none is open."""
        self._listen()
        if self._next is not None:
            asked, self._next = self._next, None
            self._shut()
            self.ask = str(asked.get("ask", ""))
            if asked.get("open"):
                self._open(asked.get("options") or {})
        if self.sensor is None:
            return False
        try:
            self._serve()
            self._read()
        except Exception as e:  # noqa: BLE001 — said; the engine asks for it again
            self._fail(e)
        return True

    def _listen(self) -> None:
        for h in self.link.received():
            if h.what != SAID:
                continue
            m = json.loads(h.value)
            if h.port == self._settings:
                self._next = m                  # (only the last asking counts)
                self._requests.clear()
            elif h.port == self._request:
                self._requests.append(m)

    def _open(self, options: dict[str, Any]) -> None:
        self._say(self._state, opening=True)
        try:
            self.sensor = s = self.make(self.options(**options))
            s.open()
        except Exception as e:  # noqa: BLE001 — said; the engine asks for it again
            self._fail(e)
            return
        self._told, self._shown = float("-inf"), None
        self._say(self._state, focal=s.focal)

    def _fail(self, e: Exception) -> None:
        self._shut()
        self._say(self._state, error=str(e) if isinstance(e, Fault) else f"{type(e).__name__}: {e}")

    def _shut(self) -> None:
        s, self.sensor = self.sensor, None
        if s is not None:
            with contextlib.suppress(Exception):
                s.close()

    def _say(self, port: int, **what: Any) -> None:
        self.link.say(port, json.dumps({"ask": self.ask, **what}).encode())

    def _serve(self) -> None:
        """The requests waiting, in order, a few at a time. One that fails is said and the rest go on;
        a `Fault` is the sensor's, and ends this connection."""
        for _ in range(min(AT_ONCE, len(self._requests))):
            m = self._requests.popleft()
            if m.get("ask") != self.ask:
                continue
            try:
                said = self.sensor.apply(m["kind"], m["value"])
            except Fault:
                raise
            except Exception as e:  # noqa: BLE001 — a request that failed is said, not fatal
                said = f"{m['kind']}: {type(e).__name__}: {e}"
            if m["kind"] == "video":
                self._shown = None
            self._tell()
            self._say(self._answer, kind=m["kind"], value=m["value"], said=said or "")

    def _tell(self) -> None:
        self._told = self.clock()
        self._say(self._info, info=self.sensor.info())

    def _read(self) -> None:
        s, now = self.sensor, self.clock()
        if now - self._told >= INFO_S and self.link.answered:
            s.poll(now)
            self._tell()
        if hasattr(s, "ir_wanted"):
            s.ir_wanted = s.o.video != "ir" and self.link.wanted(self._ir) > 0
        got = s.read()
        if got is None:
            return
        made = self.clock()
        depth, video = got
        ir = getattr(s, "ir", None)
        if video is not None and video.ndim == 2:
            ir = video if video is not self._shown else None
        elif video is not None and video is not self._shown:
            self.link.picture(self._color, video, self.clock() - made)
        self._shown = video
        if ir is not None:
            self.link.picture(self._ir, ir, self.clock() - made)
        self.link.picture(self._depth, depth, self.clock() - made)


def main(argv: list[str] | None = None) -> int:
    from .sourceprogram import engine, run

    def work(folder: Path, over: threading.Event) -> None:
        address, token = engine(folder)
        sensors: dict[str, SensorSource] = {}
        serials: set[str] = set()
        alone: Source | None = None
        try:
            while not over.is_set():
                names = offered(usbbus.units(), serials)
                for name in names:
                    if name != ADAPTOR and name not in sensors:
                        sensors[name] = SensorSource(Source(address, name, token), name.partition(":")[0]).start()
                if ADAPTOR in names and alone is None:
                    alone = Source(address, ADAPTOR, token)
                elif ADAPTOR not in names and alone is not None:
                    alone.close()
                    alone = None
                over.wait(LOOK_S)
        finally:
            closing = [threading.Thread(target=s.close) for s in sensors.values()]
            for t in closing:
                t.start()
            for t in closing:
                t.join()
            if alone is not None:
                alone.close()
    return run("kinectsource", "this computer's Kinects, as sources", work, argv)


if __name__ == "__main__":
    sys.exit(main())
