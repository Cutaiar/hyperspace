"""The hidapi road: Sony pads over USB and Bluetooth, and Joy-Cons. Used only by the program that
holds the pads (`padsource`).

**One reader thread per pad** (`HidPad`), as `padwire.UsbPad` reads a
wired 360 pad: it opens the device by path, reads feature report 0x05
(the motion calibration — and, over Bluetooth, what makes the pad switch
from its 10-byte simple report to the full one with the touchpad, the
sensors and the Edge's buttons), then reads reports as they come
(`sony.decode`), keeping the latest. A Sony pad is opened shared, a
Nintendo pad exclusively (`open_path`). Outputs go out from the same
thread — hidapi is not promised to be safe across threads on one device
— when the wanted `Effects` differ from the last sent, at most
`OUT_HZ` a second. A read that fails ends the thread; the program opens the pad
afresh while it is there.

``import hid`` (the hidapi wheel) happens only inside `available`, a
scan and an open: importing this module costs nothing.
"""

from __future__ import annotations

import threading
import time

from . import models, nintendo, sony
from .tape import Turn, codec_for, report_clock

READ_TIMEOUT_MS = 100      # a read waits at most this, so close() is quick
OUT_HZ = 60.0              # the most output reports a second
STALE_S = 0.5              # no report for this long: `latest` gives nothing (the pad reads lost)
# a Joy-Con that was asleep when it was opened (paired, so the system lists
# it, but not answering) wakes on a button press in its default mode — the
# simple report, buttons only — or on a new connection the old handle never
# hears from. So: simple reports and no full one for RESETUP_S, its setup
# is sent again; nothing at all for QUIET_S, the reader lets go and the
# program opens the pad afresh
RESETUP_S = 1.0
QUIET_S = 3.0
DRAIN_MAX = 64             # reports read in one go before the outputs get a turn
# hidapi's exclusive switch is the process's, not a device's: it is set and
# the device opened under this lock, so two readers opening at once each get
# the open they asked for
_OPEN_LOCK = threading.Lock()


def available() -> bool:
    """Can hidapi be imported here? (No: the GLFW road reads a Sony pad
    over USB with its own map, and Bluetooth waits for hidapi.)"""
    try:
        import hid  # noqa: F401
    except Exception:  # noqa: BLE001 — a wheel that will not load is no hidapi
        return False
    return True


def pad_devices(enumerate_=None) -> list[dict]:
    """hidapi's records for every pad the road reads (`models.HID_IDS`: the
    Sony pads, the Joy-Cons) plugged in or paired, one per path — the
    gamepad interface only (usage page 1, usage 5, where the platform
    says)."""
    if enumerate_ is None:
        import hid
        enumerate_ = hid.enumerate
    out, seen = [], set()
    for vid, pids in models.HID_IDS.items():
        for d in enumerate_(vid, 0):
            if d.get("product_id") not in pids:
                continue
            page, usage = d.get("usage_page"), d.get("usage")
            if page and usage and (page, usage) != (1, 5):
                continue
            if vid == models.NINTENDO_VID and _on_usb(d):
                # over USB a Joy-Con (in a grip) or a Pro Controller first wants the
                # 0x80 handshake the codec does not send: left to GLFW until a hand
                # has checked one
                continue
            path = d.get("path")
            if path in seen:
                continue
            seen.add(path)
            out.append(d)
    return out



def _exclusive(hid_module, on: bool) -> None:
    """Set hidapi's macOS switch for the opens that follow: exclusive (the
    device seized: macOS's drivers and GLFW get none of its reports) or shared. The wheel
    exports the call without wrapping it; where the platform has no such
    switch (hidraw is always shared) nothing is done."""
    try:
        import ctypes
        ctypes.CDLL(hid_module.__file__).hid_darwin_set_open_exclusive(1 if on else 0)
    except (AttributeError, OSError):
        pass


def open_path(path, shared: bool):
    """A hidapi device opened by path, shared or exclusively.

    macOS's own game controller driver times a Bluetooth pad's idleness
    from the reports it reads, and disconnects the pad after fifteen
    minutes of none. An exclusive open takes every report away from that
    driver, so a pad in use reads to it as idle: a pad that driver
    disconnects is opened shared."""
    import hid
    with _OPEN_LOCK:
        _exclusive(hid, not shared)
        dev = hid.device()
        dev.open_path(path)
    return dev


def _bt_hint(info: dict) -> bool | None:
    """What hidapi says about the link, where it says (0.14's bus_type:
    2 is Bluetooth); None when it does not."""
    bus = info.get("bus_type")
    if bus is None:
        return None
    return int(bus) == 2


def _on_usb(info: dict) -> bool:
    """Is this device on a USB bus? hidapi's bus_type where it says (1);
    before 0.14 the interface number tells: a USB device has one (0 or
    more), a Bluetooth device reports −1 (a Joy-Con over Bluetooth on
    macOS). Unknown both ways reads as USB — a Nintendo pad
    is never seized on a guess."""
    hint = _bt_hint(info)
    if hint is not None:
        return not hint
    iface = info.get("interface_number")
    if iface is None:
        return True
    return int(iface) >= 0


class HidPad:
    """One pad read over hidapi on a thread of its own — a Sony pad, or a
    Joy-Con, each through its codec (`codec_for`). `latest()`
    is the newest `sony.Frame` (None before the first, or once stale);
    `send(effects)` asks for an output; `close()` stops the thread.
    `opener` makes the device (tests hand in a fake). `shared` says how
    the device is opened (`open_path`); None is the codec's own: a Sony
    pad shared, so macOS sees it in use and leaves it connected, a
    Nintendo pad exclusively, so no other driver's setup crosses the
    codec's."""

    road = "hid"

    def __init__(self, info: dict, start: bool = True, opener=None, recorder=None,
                 shared: bool | None = None):
        self.info = dict(info)
        self.path = info.get("path")
        self.vid = int(info.get("vendor_id") or 0)
        self.pid = int(info.get("product_id") or 0)
        self.serial = str(info.get("serial_number") or "")
        self.model = models.by_ids(self.vid, self.pid)
        self.name = self.model.name
        self.codec = codec_for(self.model)
        self.nintendo = self.codec is nintendo
        self.kind = models.nintendo_kind(self.model.id) if self.nintendo else ""
        self.shared = (not self.nintendo) if shared is None else bool(shared)
        self.bt_hint = _bt_hint(self.info)    # what hidapi said of the link, if it did
        self.transport = ""          # "usb" / "bluetooth", once a report says
        self.calibration = self.codec.Calibration()
        # the sensors' axes, this pad's own (a Joy-Con's per side; a Sony pad's the default)
        self.axis_map = nintendo.axis_map_for(self.kind) if self.nintendo else None
        self.flash: dict = {}        # a Joy-Con's SPI records read at connect (the probe asks)
        self.recentred = False       # …and whether its stick's rest became its centre
        self.note = ""
        self.recorder = recorder
        self.opener = opener
        self._lock = threading.Lock()
        self._raw: bytes | None = None       # the newest report, decoded on `latest`
        self._raw_t = 0.0
        # the gyro integrated here, every report (`take_turn`)
        self._turn = Turn(learn=self.nintendo)
        self._frame: sony.Frame | None = None
        self._frame_of: bytes | None = None
        self.update_version = 0
        self.usb_len: int | None = None      # the USB output length macOS took
        self.tags: set[int] = set()          # BT byte 1's low nibbles seen (the probe asks)
        self._want: sony.Effects | None = None
        self._sent_key = None
        self._sent_t = 0.0
        self._sent_leds: int | None = None   # a Joy-Con's player lights as last sent
        self._seq = 0
        self._alive = True
        self._started_full = False
        self.reports = 0
        self._seen: dict[int, float] = {}    # report id → when it last came (`_tend`)
        self._opened_t = time.monotonic()
        self._setup_t = self._opened_t
        self._thread = None
        if start:
            self._thread = threading.Thread(target=self._run, name="hyperspace-hidpad",
                                            daemon=True)
            self._thread.start()

    @property
    def alive(self) -> bool:
        return self._alive

    @property
    def bluetooth(self) -> bool:
        return self.transport == "bluetooth"

    def latest(self) -> sony.Frame | None:
        """The newest report, decoded here — once a frame, on the caller's
        thread, not once per report (a pad sends 250–1000 a second)."""
        with self._lock:
            raw, t = self._raw, self._raw_t
        if raw is None or time.monotonic() - t > STALE_S:
            return None
        if raw is not self._frame_of:
            f = self._decode(raw)
            if f is not None:          # a refused report (a mic report, a bad CRC, a reply):
                self._frame = f        # the last good one stands, so nothing re-fires
            self._frame_of = raw
        return self._frame

    def take_turn(self) -> tuple[tuple[float, float, float], int]:
        """The degrees turned about the sensor's x, y, z (calibrated, not yet
        through the pad's axis map) since the last call, and how many
        reports said so — summed on the reader's thread every report, so a
        1000 Hz pad loses no report to a slow frame and the frame decodes
        only `latest`. None turned and 0 while no report came."""
        with self._lock:
            return self._turn.take()

    def _decode(self, raw: bytes):
        return self.codec.decode_frame(raw, self)

    @property
    def rumble_v2(self) -> bool:
        """The Edge always takes rumble v2; a DualSense from update 0x0215
        (Linux's threshold; spec §4.3)."""
        return self.model.id == "edge" or self.update_version >= sony.RUMBLE_V2_VERSION

    def send(self, effects: sony.Effects) -> None:
        with self._lock:
            self._want = effects

    def close(self) -> None:
        """The thread ends, its last report a neutral one."""
        self._alive = False

    def join(self, s: float = 0.5) -> None:
        """Wait at most `s` for that."""
        if self._thread is not None:
            self._thread.join(s)

    # ---- the thread ----

    def _open(self):
        if self.opener is not None:
            return self.opener(self.info)
        return open_path(self.path, self.shared)

    def _run(self) -> None:
        dev = None
        try:
            dev = self._open()
            hint = _bt_hint(self.info)
            if hint is not None:
                self.transport = "bluetooth" if hint else "usb"
            self._opened_t = time.monotonic()
            self._calibrate(dev)
            self._setup_t = time.monotonic()    # quiet is counted from here: a deaf setup is slow
            in_len = self.codec.IN_LEN
            while self._alive:
                data = dev.read(in_len, READ_TIMEOUT_MS)
                n = 0
                while data:            # drain what queued (hidapi keeps 30): the newest wins
                    self._take(bytes(data))
                    n += 1
                    data = dev.read(in_len, 1) if n < DRAIN_MAX else None
                self._write(dev)
                if not self._tend(dev, time.monotonic()):
                    break
            self._neutral(dev)
        except Exception as e:  # noqa: BLE001 — unplugged, refused, a Bluetooth drop
            self.note = f"{type(e).__name__}: {e}"[:120]
        finally:
            self._alive = False
            if dev is not None:
                try:
                    dev.close()
                except Exception:  # noqa: BLE001, S110 — closing a gone device is best-effort
                    pass

    def _tend(self, dev, now: float) -> bool:
        """A Joy-Con woken after it was opened (`RESETUP_S`, `QUIET_S`):
        its setup sent again when it reads only the simple report; False —
        the reader lets go, the program opens it afresh — when nothing at all
        has come for `QUIET_S` since the open or the last report. A Sony
        pad streams from the moment it is open: nothing to tend."""
        if not self.nintendo:
            return True
        last = max(self._seen.values(), default=self._opened_t)
        if now - max(last, self._setup_t) > QUIET_S:
            self.note = "quiet — opened again (asleep, or a new connection)"
            return False
        full = self._seen.get(nintendo.REPORT_FULL, float("-inf"))
        simple = self._seen.get(nintendo.REPORT_SIMPLE, float("-inf"))
        if simple > full and now - max(full, self._setup_t) > RESETUP_S:
            self._setup_t = now
            self._calibrate(dev)
            self._setup_t = time.monotonic()
        return True

    def _calibrate(self, dev) -> None:
        """The codec's connect sequence (`setup`): a Sony pad's feature
        reads (the motion calibration, and over Bluetooth the switch to
        the full report; the firmware's update version), a Joy-Con's
        subcommands (the full report mode, sensors and rumble on, each
        acknowledged), its flash reads and its stick's rest."""
        try:
            self.codec.setup(dev, self)
        except Exception as e:  # noqa: BLE001 — a pad that will not answer still reads
            self.note = f"setup: {type(e).__name__}: {e}"[:120]

    def _take(self, r: bytes, t: float | None = None) -> None:
        """One report off the wire, at `t` (monotonic; now when not said —
        a test says when its reports came)."""
        if self.recorder is not None:
            self.recorder.write(r)
        if not r:
            return
        link = self.codec.accepts(r, self)
        if link is None:
            return
        if link == "bluetooth" or not self.transport:   # a BT report settles it; USB only if unsaid
            self.transport = link
        t = time.monotonic() if t is None else t
        self._seen[r[0]] = t
        samples = self._gyro_of(r)
        with self._lock:
            self._raw, self._raw_t = r, t
            if samples is not None:
                self._turn.add(samples, t, self.calibration, report_clock(self.codec, r))
            self.reports += 1

    def _gyro_of(self, r: bytes):
        f = getattr(self.codec, "gyro_of", None)
        return f(r, self) if f is not None else None

    def _write(self, dev) -> None:
        with self._lock:
            want = self._want
        if want is None or not self.transport:
            return
        now = time.monotonic()
        if now - self._sent_t < 1.0 / OUT_HZ:
            return
        # the codec sends what changed (a Sony pad's take-over first; a
        # Joy-Con's rumble again while it is on), or nothing
        if self.codec.write(dev, self, want, now):
            self._sent_key, self._sent_t = want.key(), now

    def _neutral(self, dev) -> None:
        """On the way out, after outputs were sent: rumble stopped and the
        triggers freed (the light keeps its colour), so nothing goes on
        shaking or pushing back after the app lets go."""
        with self._lock:
            want = self._want
        if self._sent_key is None or want is None:
            return
        try:
            self.codec.calm(dev, self, want)
        except Exception:  # noqa: BLE001, S110 — a pad already gone needs no calming
            pass

    def _next_seq(self) -> int:
        self._seq = (self._seq + 1) & 0x0F
        return self._seq

    def _usb_len(self) -> int:
        if self.usb_len is not None:
            return self.usb_len
        return sony.USB_OUT_LENS.get(self.model.id, (sony.USB_OUT_LEN,))[0]

    def _send(self, dev, report: bytes, first: bool = False) -> None:
        """Write one report. Over USB the length macOS takes is learned:
        the descriptor's first, then the others SDL and Linux send
        (`sony.USB_OUT_LENS`; spec §9 1) — a refusal is tried once each."""
        if self.bluetooth or self.usb_len is not None:
            dev.write(report)
            return
        last = None
        for n in sony.USB_OUT_LENS.get(self.model.id, (sony.USB_OUT_LEN,)):
            r = (bytes(report) + bytes(n))[:n]
            try:
                if dev.write(r) > 0:
                    self.usb_len = n
                    return
            except Exception as e:  # noqa: BLE001 — the next length is tried
                last = e
        if last is not None:
            raise last
