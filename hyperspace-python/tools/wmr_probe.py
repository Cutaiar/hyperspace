"""Find, connect and watch an HP Reverb G2 controller paired to this Mac
over Bluetooth, and answer the questions only the controller can.

    uv run python tools/wmr_probe.py --list            # every Windows Mixed Reality controller hidapi sees
    uv run python tools/wmr_probe.py                   # connect every one, read its calibration, watch it live
    uv run python tools/wmr_probe.py --listen          # watch what it sends with no command sent
    uv run python tools/wmr_probe.py --record reverb.jsonl          # …and keep a tape of every report
    uv run python tools/wmr_probe.py --check --side left --out reverb-left.json --record reverb-left.jsonl
    uv run python tools/wmr_probe.py --dongle usb:2357:0604 --want 2   # both, through a USB dongle

**Pairing.** Hold the Windows button until the controller turns on. Take
off the battery cover and press the small button near the wrist-strap end
until the ring flashes half on, half off. Then pick it in System Settings ▸
Bluetooth ("Motion controller - Left" / "- Right"); it buzzes once paired.
A controller paired to a headset's radio has to be paired again here. Close
anything else holding it: hidapi opens it exclusively.

macOS's own Bluetooth stack cannot pair a Reverb G2 controller: it runs
service discovery before pairing, and the controller stops answering
discovery on a link that is not yet paired, so the link drops after 5 s and
the controller never becomes a HID device. ``--dongle`` reads the controllers
through a USB Bluetooth dongle instead, paired by this tool's own host stack
(`wmr_bumble`): put each in pairing mode and leave System Settings alone.

**Connecting** sends the controller the commands a Windows Mixed Reality
driver sends over Bluetooth, in order: a reset of its internal state, a
restart of its tasks, reads of firmware blocks 0 (the firmware revision
and the calibration's size), 3 (the serial number) and 2 (the calibration,
a JSON document XOR-ed with `wmr_config_key.KEY`), then status reports on
and the motion sensors on. Nothing is written to the controller's storage.
The calibration is saved beside ``--out`` (``<out>.<side>-config.json``):
the LEDs' positions and normals and the sensors' placement and bias.

**The tape** (``--record``) opens with a `header` line holding the absolute
``time.monotonic()`` it started at; every later line is a report or a note,
its ``t`` in seconds since then.

**Live**, a line a second per controller: buttons, stick, trigger, grip,
battery, |accel| in g and the turn in deg/s (scaled, not calibrated: the
calibration's mix matrix and bias are not applied), the report rate as it
arrives, the sensor's own sample period from its clock (100 ns a tick),
the arrival gap's median and 95th percentile, how many reports came in a
burst (within `BURST_S` of the one before: Bluetooth coalescing), and how
many samples the clock says were lost.

**--check** walks one controller through the spike's questions — the link,
what it sends unasked, whether the connect is answered, whether the ring
is lit to the eye and to a phone's front camera before and after the
sensors are on, the rates held still, every byte that moves when each
control is used, and the sensors' range in a hard shake — each step
waiting for Enter. The answers and measurements go to ``--out``; hand it
back with the calibration and the tape.
"""

from __future__ import annotations

import argparse
import json
import platform
import signal
import statistics
import struct
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

try:
    from tools.wmr_config_key import KEY
except ImportError:  # run as a script: tools/ is the first path entry
    from wmr_config_key import KEY

MICROSOFT_VID = 0x045E
CONTROLLER_PIDS = {0x066A: "reverb-g2", 0x065B: "wmr", 0x065D: "odyssey"}
NAME_HINT = "motion controller"

CMD_REPORT = 0x06            # the report id every command goes out on
CMD_LEN = 64
RESPONSE_LEN = 78
FW_READ = 0x02               # cmd id, and the response's report id, of a firmware block read
INPUT_REPORT = 0x01
INPUT_LEN = 45               # the report id and 44 bytes
STATUS_ON = bytes([0x06, 0x03, 0x01, 0x00, 0x02])
SENSORS_ON = bytes([0x06, 0x03, 0x02, 0xE1, 0x02])

TICK_S = 100e-9              # the sensor clock's tick
ACCEL_PER_MPS2 = 98000 / 2   # raw counts per m/s² (about; uncalibrated)
GYRO_RAD_PER_COUNT = 1e-5    # rad/s per raw count (about; uncalibrated)
G = 9.80665
BURST_S = 0.0005             # an arrival this soon after the last came in the same Bluetooth packet
READ_TIMEOUT_MS = 250
BLOCK_MAX = 1 << 20


# ---- the bytes ----

def fw_cmd(cmd_id: int, block_id: int = 0, addr: int = 0) -> bytes:
    """A 64-byte command: report id, command, block, a little-endian address."""
    head = struct.pack("<BBBI", CMD_REPORT, cmd_id, block_id, addr & 0xFFFFFFFF)
    return head + bytes(CMD_LEN - len(head))


def padded(cmd: bytes) -> bytes:
    return cmd + bytes(CMD_LEN - len(cmd))


@dataclass(frozen=True)
class FwResponse:
    code: int
    cmd_echo: int
    block_echo: int
    remain: int              # bytes of the block still to come after this one
    data: bytes


def parse_fw_response(r: bytes) -> FwResponse | None:
    """A command's answer: report id, 0, the command echoed, 0, the block
    echoed, the bytes left in the block (le32), this answer's length, the
    data. None for anything shorter than its header."""
    if len(r) < 10:
        return None
    code, _, cmd, _, blk, remain, n = struct.unpack_from("<BBBBBIB", r)
    return FwResponse(code, cmd, blk, remain, bytes(r[10:10 + min(n, len(r) - 10)]))


def deobfuscate(block: bytes) -> bytes:
    """The calibration block's JSON: two bytes of length, then the text
    XOR-ed with `KEY`; trailing NULs dropped."""
    body = block[2:]
    return bytes(b ^ KEY[i % len(KEY)] for i, b in enumerate(body)).rstrip(b"\0")


def _i24(b: bytes, o: int) -> int:
    v = b[o] | b[o + 1] << 8 | b[o + 2] << 16
    return v - (1 << 24) if v & 0x800000 else v


@dataclass(frozen=True)
class Input:
    """One input report of a Reverb G2 controller, scaled but uncalibrated:
    one sensor sample. The report after a sensor restart (each reset, each
    firmware read) has all-zero sensors and 0x02 where `rest[6]` is normally
    0x03; it is no sample."""
    stick_click: bool
    home: bool
    menu: bool
    grip_click: bool
    pairing: bool
    a_x: bool
    b_y: bool
    stick: tuple[float, float]   # −1…1
    trigger: float               # 0…1
    grip: float                  # 0…1
    battery: int
    accel_raw: tuple[int, int, int]
    gyro_raw: tuple[int, int, int]
    temperature: int
    ticks: int                   # the sensor clock, 32 bits of `TICK_S`
    rest: bytes                  # the 12 bytes after the clock, not yet understood

    @property
    def accel_g(self) -> tuple[float, ...]:
        return tuple(v / ACCEL_PER_MPS2 / G for v in self.accel_raw)

    @property
    def gyro_dps(self) -> tuple[float, ...]:
        return tuple(v * GYRO_RAD_PER_COUNT * 57.29578 for v in self.gyro_raw)

    def buttons(self) -> str:
        names = (("stick", self.stick_click), ("home", self.home), ("menu", self.menu),
                 ("grip", self.grip_click), ("pair", self.pairing), ("A/X", self.a_x),
                 ("B/Y", self.b_y))
        return " ".join(n for n, on in names if on) or "-"


def decode_input(r: bytes) -> Input | None:
    """Report 0x01 of a Reverb G2 controller; None for any other report."""
    if len(r) != INPUT_LEN or r[0] != INPUT_REPORT:
        return None
    b = r[1:]
    sx = b[1] | (b[2] & 0x0F) << 8
    sy = b[2] >> 4 | b[3] << 4
    return Input(
        stick_click=bool(b[0] & 0x01), home=bool(b[0] & 0x02), menu=bool(b[0] & 0x04),
        grip_click=bool(b[0] & 0x08), pairing=bool(b[0] & 0x20),
        a_x=bool(b[6] & 0x02), b_y=bool(b[6] & 0x01),
        stick=(min(1.0, (sx - 0x7FF) / 0x7FF), min(1.0, (sy - 0x7FF) / 0x7FF)),
        trigger=b[4] / 255, grip=b[5] / 255, battery=b[7],
        accel_raw=(_i24(b, 8), _i24(b, 11), _i24(b, 14)),
        temperature=struct.unpack_from("<h", b, 17)[0],
        gyro_raw=(_i24(b, 19), _i24(b, 22), _i24(b, 25)),
        ticks=struct.unpack_from("<I", b, 28)[0],
        rest=bytes(b[32:44]),
    )


def summarise_config(text: bytes) -> dict:
    """What the calibration holds: how many LEDs and sensors, and the first
    LED's position and normal. A document that will not parse says so."""
    try:
        doc = json.loads(text.decode("utf-8", errors="replace"))
        info = doc["CalibrationInformation"]
    except (ValueError, KeyError, TypeError) as e:
        return {"parsed": False, "why": f"{type(e).__name__}: {e}"[:200]}
    leds = info.get("ControllerLeds") or []
    sensors = [s.get("SensorType", "?") for s in info.get("InertialSensors") or []]
    return {"parsed": True, "leds": len(leds), "first_led": leds[0] if leds else None,
            "sensors": sensors, "keys": sorted(info)}


# ---- the timing ----

@dataclass
class Timing:
    """Arrival times on this Mac and the sensor's own clock, report by report."""
    arrivals: list[float] = field(default_factory=list)
    ticks: list[int] = field(default_factory=list)
    other: dict[int, int] = field(default_factory=dict)   # report id → count, for every non-input report

    def add(self, t: float, r: bytes) -> Input | None:
        x = decode_input(r)
        if x is None:
            rid = r[0] if r else -1
            self.other[rid] = self.other.get(rid, 0) + 1
            return None
        self.arrivals.append(t)
        self.ticks.append(x.ticks)
        return x

    def summary(self) -> dict:
        n = len(self.arrivals)
        if n < 3:
            return {"reports": n, "other_reports": dict(self.other)}
        gaps = [b - a for a, b in zip(self.arrivals, self.arrivals[1:])]
        steps = [(b - a) & 0xFFFFFFFF for a, b in zip(self.ticks, self.ticks[1:])]
        period = statistics.median(steps) * TICK_S if steps else 0.0
        lost = sum(max(0, round(s * TICK_S / period) - 1) for s in steps) if period > 0 else 0
        span = self.arrivals[-1] - self.arrivals[0]
        q = sorted(gaps)
        return {
            "reports": n,
            "rate_hz": round((n - 1) / span, 1) if span > 0 else None,
            "sample_period_ms": round(period * 1e3, 3),
            "sample_rate_hz": round(1 / period, 1) if period > 0 else None,
            "gap_median_ms": round(q[len(q) // 2] * 1e3, 2),
            "gap_p95_ms": round(q[int(len(q) * 0.95)] * 1e3, 2),
            "gap_max_ms": round(q[-1] * 1e3, 2),
            "in_bursts": sum(g < BURST_S for g in gaps),
            "lost_samples": lost,
            "other_reports": {f"0x{k:02x}": v for k, v in self.other.items()},
        }


# ---- the controller ----

def controllers(enumerate_=None) -> list[dict]:
    """hidapi's records for every Windows Mixed Reality controller, one per path."""
    if enumerate_ is None:
        import hid
        enumerate_ = hid.enumerate
    out, seen = [], set()
    for d in enumerate_(0, 0):
        name = (d.get("product_string") or "").lower()
        ours = d.get("vendor_id") == MICROSOFT_VID and d.get("product_id") in CONTROLLER_PIDS
        if not (ours or NAME_HINT in name) or d.get("path") in seen:
            continue
        seen.add(d.get("path"))
        out.append(d)
    return out


def side_of(d: dict) -> str:
    name = (d.get("product_string") or "").lower()
    return "left" if "left" in name else "right" if "right" in name else "unknown"


def describe(d: dict) -> str:
    bus = {1: "usb", 2: "bluetooth"}.get(d.get("bus_type"), "?")
    if d.get("vendor_id") is None:
        return f"{d.get('product_string')!r}  {bus} through the dongle  address {d.get('path')}"
    kind = CONTROLLER_PIDS.get(d.get("product_id"), "not a known controller")
    return (f"{d.get('product_string')!r}  {d.get('vendor_id') or 0:04x}:{d.get('product_id') or 0:04x} "
            f"({kind})  {bus}  usage {d.get('usage_page') or 0:#06x}/{d.get('usage') or 0:#04x}  "
            f"path {d.get('path')!r}")


def header(t0: float) -> dict:
    """A tape's first line: the absolute `time.monotonic()` its `t` counts
    from and the host, so another process's recording on the same Mac lines
    up with it (`t0 + t` is that process's clock)."""
    return {"t0_monotonic": t0, "host": platform.node(), "tick_s": TICK_S}


class Tape:
    """Every report, timed, as JSON lines after a `header`; notes between them."""

    def __init__(self, path: Path | None):
        self.f = path.open("w") if path else None
        self.t0 = time.monotonic()
        self.lock = threading.Lock()
        if self.f:
            self.f.write(json.dumps(header(self.t0)) + "\n")

    def report(self, side: str, t: float, r: bytes) -> None:
        if self.f:
            with self.lock:
                self.f.write(json.dumps({"t": round(t - self.t0, 5), "side": side, "r": r.hex()}) + "\n")

    def note(self, text: str) -> None:
        if self.f:
            with self.lock:
                self.f.write(json.dumps({"t": round(time.monotonic() - self.t0, 5), "note": text}) + "\n")
                self.f.flush()

    def close(self) -> None:
        if self.f:
            self.f.close()


class Controller:
    """One controller: the connect, the firmware reads, a reader thread."""

    def __init__(self, info: dict, tape: Tape, dev=None):
        self.info, self.side, self.tape = info, side_of(info), tape
        if dev is None:
            import hid
            dev = hid.device()
            dev.open_path(info["path"])
        self.dev = dev
        self.timing = Timing()
        self.last: Input | None = None
        self.log: list[dict] = []          # every command sent and what came back
        self._alive = False
        self._thread: threading.Thread | None = None

    def read(self, timeout_ms: int = READ_TIMEOUT_MS) -> bytes:
        r = bytes(self.dev.read(256, timeout_ms) or b"")
        if r:
            t = getattr(self.dev, "arrival", None) or time.monotonic()
            self.tape.report(self.side, t, r)
            x = self.timing.add(t, r)
            if x is not None:
                self.last = x
        return r

    def send(self, cmd: bytes) -> int:
        n = self.dev.write(cmd)
        self.log.append({"sent": cmd[:8].hex(), "written": n})
        return n

    def command(self, cmd: bytes, answer: int, wait_s: float = 0.25) -> FwResponse | None:
        """Send a command and wait for its answer on report `answer`, the
        sensor's reports read and kept meanwhile."""
        self.send(cmd)
        end = time.monotonic() + wait_s
        while time.monotonic() < end:
            r = self.read(int(wait_s * 1000))
            if r and r[0] == answer:
                resp = parse_fw_response(r)
                self.log[-1].update(answer=r[:12].hex(), length=len(r))
                return resp
        self.log[-1].update(answer=None)
        return None

    def read_block(self, block: int) -> bytes | None:
        first = self.command(fw_cmd(FW_READ, block, 0xFFFFFFFF), FW_READ)
        if first is None:
            return None
        total = first.remain + len(first.data)
        if total == 0 or total > BLOCK_MAX:
            return None
        data = bytearray(first.data)
        while len(data) < total:
            time.sleep(0.01)
            nxt = self.command(fw_cmd(FW_READ, block, total - len(data)), FW_READ)
            if nxt is None or not nxt.data:
                return None
            data += nxt.data
        return bytes(data[:total])

    def connect(self, config_out: Path | None) -> dict:
        """The connect sequence; what each step answered."""
        out: dict = {}
        out["reset_answered"] = self.command(fw_cmd(0x00), CMD_REPORT) is not None
        out["restart_answered"] = self.command(fw_cmd(0x04, 0xC1, 0x02), CMD_REPORT) is not None
        b0 = self.read_block(0x00)
        if b0 and len(b0) >= 0x36:
            out["fw_revision"] = f"{struct.unpack_from('<I', b0, 0x14)[0]:x}"
            out["calibration_size"] = struct.unpack_from("<H", b0, 0x34)[0]
        out["block0_bytes"] = len(b0) if b0 else None
        b3 = self.read_block(0x03)
        if b3 and len(b3) >= 0x94:
            out["serial"] = b3[0x84:0x94].rstrip(b"\0").decode("ascii", errors="replace")
        b2 = self.read_block(0x02)
        out["config_bytes"] = len(b2) if b2 else None
        if b2:
            text = deobfuscate(b2)
            out["config"] = summarise_config(text)
            if config_out:
                path = config_out.with_name(f"{config_out.stem}.{self.side}-config.json")
                path.write_bytes(text)
                out["config_file"] = str(path)
        self.send(padded(STATUS_ON))
        self.send(padded(SENSORS_ON))
        return out

    def start(self) -> None:
        self._alive = True
        self._thread = threading.Thread(target=self._run, name=f"wmr-{self.side}", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while self._alive:
            try:
                self.read()
            except OSError as e:
                self.log.append({"read_error": str(e)})
                self._alive = False

    def stop(self) -> None:
        self._alive = False
        if self._thread:
            self._thread.join(1.0)

    def close(self) -> None:
        self.stop()
        self.dev.close()


# ---- the modes ----

def line(c: Controller) -> str:
    x, s = c.last, c.timing.summary()
    if x is None:
        return f"{c.side:5}  no input report yet  other {s.get('other_reports')}"
    a = sum(v * v for v in x.accel_g) ** 0.5
    w = sum(v * v for v in x.gyro_dps) ** 0.5
    return (f"{c.side:5}  {x.buttons():18} stick {x.stick[0]:+.2f} {x.stick[1]:+.2f}  "
            f"trig {x.trigger:.2f} grip {x.grip:.2f}  batt {x.battery:3}  "
            f"|a| {a:.3f} g  turn {w:7.1f} °/s  {s.get('rate_hz')} Hz in, "
            f"sensor {s.get('sample_rate_hz')} Hz  gap {s.get('gap_median_ms')}/{s.get('gap_p95_ms')} ms  "
            f"bursts {s.get('in_bursts')}  lost {s.get('lost_samples')}")


def watch(cs: list[Controller], tape: Tape) -> None:
    for c in cs:
        c.timing = Timing()
        c.start()
    print("Ctrl-C to stop.")
    try:
        while True:
            time.sleep(1.0)
            for c in cs:
                print(line(c))
    except KeyboardInterrupt:
        pass
    for c in cs:
        print(f"{c.side}: {json.dumps(c.timing.summary())}")


def ask(prompt: str, tape: Tape) -> str:
    answer = input(f"\n{prompt}\n> ").strip()
    tape.note(f"{prompt} → {answer}")
    return answer


def measure(c: Controller, seconds: float, tape: Tape, label: str) -> dict:
    """Read for `seconds` on this thread; the timing, the sensors' ranges and
    which input bytes moved."""
    while c.read(1):     # what came in while the prompt waited is not this step's
        pass
    c.timing = Timing()
    tape.note(f"start {label}")
    first: bytes | None = None
    moved: set[int] = set()
    acc, gyr = [], []
    raw = 0
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        r = c.read(100)
        x = decode_input(r)
        if x is None:
            continue
        first = first or r
        moved |= {i for i, (p, q) in enumerate(zip(first, r)) if p != q}
        acc.append(sum(v * v for v in x.accel_g) ** 0.5)
        gyr.append(sum(v * v for v in x.gyro_dps) ** 0.5)
        raw = max(raw, *(abs(v) for v in x.accel_raw + x.gyro_raw))
    tape.note(f"end {label}")
    out = c.timing.summary()
    if acc:
        out.update(accel_g_min=round(min(acc), 3), accel_g_max=round(max(acc), 3),
                   accel_g_median=round(statistics.median(acc), 4),
                   turn_dps_median=round(statistics.median(gyr), 2), turn_dps_max=round(max(gyr), 1),
                   raw_max=raw, raw_at_limit=raw >= (1 << 23) - 1)
    out["bytes_moved"] = sorted(moved)
    return out


def check(info: dict, tape: Tape, out: Path, dev=None) -> None:
    found: dict = {"device": {k: info.get(k) for k in
                              ("vendor_id", "product_id", "product_string", "manufacturer_string",
                               "serial_number", "bus_type", "usage_page", "usage", "interface_number")}}
    found["device"]["path"] = repr(info.get("path"))

    def save() -> None:
        out.write_text(json.dumps(found, indent=2, default=str))

    print(f"Checking {describe(info)}")
    c = Controller(info, tape, dev)
    try:
        found["led_paired"] = ask("Before anything is sent: is the ring lit to your eye? "
                                  "(steady / flashing / off)", tape)
        found["led_paired_phone"] = ask("And through a phone's front camera (selfie camera)? "
                                        "(steady / flashing / off / brighter than by eye)", tape)
        print("Listening for 3 s with nothing sent…")
        found["unasked"] = measure(c, 3.0, tape, "unasked")
        save()
        print("Connecting…")
        found["connect"] = c.connect(out)
        found["commands"] = c.log
        save()
        print(json.dumps(found["connect"], indent=2, default=str))
        found["led_on"] = ask("Sensors are on now. The ring to your eye? (steady / flashing / off)", tape)
        found["led_on_phone"] = ask("And through the phone's front camera? "
                                    "(steady / flashing / off; film 5 s of it if you can)", tape)
        ask("Put it down flat and still, then press Enter (10 s).", tape)
        found["still"] = measure(c, 10.0, tape, "still")
        save()
        print(json.dumps(found["still"], indent=2))
        controls = {}
        for name in ("trigger", "grip", "stick round its edge", "stick click", "A or X", "B or Y",
                     "menu", "Windows button (tap only)"):
            ask(f"Press Enter, then work the {name} for 4 s.", tape)
            controls[name] = measure(c, 4.0, tape, name)["bytes_moved"]
            print(f"  bytes that moved: {controls[name]}")
        found["controls"] = controls
        save()
        ask("Press Enter, then shake it hard and spin it for 5 s.", tape)
        found["shake"] = measure(c, 5.0, tape, "shake")
        print(json.dumps(found["shake"], indent=2))
        found["notes"] = ask("Anything else you saw (the ring, a buzz, a drop)?", tape)
    finally:
        found["commands"] = c.log
        save()
        c.close()
    print(f"\nWritten {out}. Hand it back with the config file and the tape.")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--list", action="store_true", help="list the controllers and stop")
    p.add_argument("--listen", action="store_true", help="watch with no command sent")
    p.add_argument("--check", action="store_true", help="the guided checks, one controller")
    p.add_argument("--side", choices=("left", "right", "any"), default="any")
    p.add_argument("--record", type=Path, help="keep every report in this JSON-lines tape")
    p.add_argument("--out", type=Path, default=Path("reverb-findings.json"))
    p.add_argument("--dongle", metavar="TRANSPORT",
                   help="read through a USB Bluetooth dongle, e.g. usb:2357:0604")
    p.add_argument("--keys", type=Path, help="the dongle's link keys (default ~/Hyperspace/reverb-g2-keys.json)")
    p.add_argument("--want", type=int, default=1, help="with --dongle: how many controllers to wait for")
    p.add_argument("--scan-s", type=float, default=120.0, help="with --dongle: how long to wait for them")
    a = p.parse_args(argv)
    signal.signal(signal.SIGINT, signal.default_int_handler)  # a shell's `&` starts it with SIGINT ignored
    if a.dongle:
        return main_dongle(a)

    try:
        found = controllers()
    except ImportError:
        print("hidapi is not installed: run `uv sync` in hyperspace-python/", file=sys.stderr)
        return 2
    if a.side != "any":
        found = [d for d in found if side_of(d) == a.side]
    if a.list or not found:
        if not found:
            print("No Windows Mixed Reality controller found. Paired in System Settings ▸ Bluetooth, "
                  "and switched on (hold the Windows button)? Every HID device hidapi sees:")
            import hid
            for d in hid.enumerate(0, 0):
                print("  " + describe(d))
            return 1
        for d in found:
            print(describe(d))
        return 0

    tape = Tape(a.record)
    try:
        if a.check:
            check(found[0], tape, a.out)
            return 0
        cs = [Controller(d, tape) for d in found]
        try:
            if not a.listen:
                for c in cs:
                    print(f"{c.side}: connecting…")
                    print(json.dumps(c.connect(a.out), indent=2, default=str))
            watch(cs, tape)
        finally:
            for c in cs:
                c.close()
    finally:
        tape.close()
    return 0


def main_dongle(a) -> int:
    """`main` with the controllers paired and read through a USB dongle."""
    try:
        from tools import wmr_bumble
    except ImportError:  # run as a script: tools/ is the first path entry
        import wmr_bumble
    missing = wmr_bumble.missing_firmware(wmr_bumble.firmware_dir())
    if missing:
        print(f"The dongle's firmware is missing ({', '.join(missing)}): "
              "run `uv run python tools/wmr_bumble.py --fetch-firmware` once.", file=sys.stderr)
        return 2
    radio = wmr_bumble.Radio(a.dongle, a.keys or wmr_bumble.KEYS)
    tape = Tape(a.record)
    try:
        bonded = radio.bonded()
        print(f"Waiting up to {a.scan_s:.0f} s for {a.want} controller(s): put a new one in pairing "
              f"mode; switch on one that has paired here before ({len(bonded)} known).")
        links = radio.find(a.want, a.scan_s)
        if a.side != "any":
            links = [k for k in links if side_of(k.info()) == a.side]
        if not links:
            print("No controller connected.")
            return 1
        for k in links:
            print(describe(k.info()))
        if a.list:
            return 0
        if a.check:
            check(links[0].info(), tape, a.out, links[0])
            return 0
        cs = [Controller(k.info(), tape, k) for k in links]
        if not a.listen:
            for c in cs:
                print(f"{c.side}: connecting…")
                print(json.dumps(c.connect(a.out), indent=2, default=str))
        watch(cs, tape)
        for c in cs:
            c.stop()
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # a second Ctrl-C must not cut the radio's shutdown
        tape.close()
        radio.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
